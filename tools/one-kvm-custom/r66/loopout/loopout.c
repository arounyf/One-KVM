// loopout.c — one-kvm 内嵌 HDMI 环出引擎（C 部分）
//
// 链路：调用方把采集帧（NV12 / RGB888）交给 loopout_submit，
//       本模块拷贝进 rockchip GEM 缓冲，注册成 DRM framebuffer，
//       在 HDMI-A 连接器的 CRTC 上原子翻页。
//
// 为什么用 GEM 而不是导入 V4L2 dmabuf：R66 的 VOP 不认导入缓冲的 NV12（纯绿），
// 原厂 JetKVM 也是用自己分配的 GEM（framebuffer imported=no）。
//
// 编译：aarch64-linux-gnu-gcc -O2 -fPIC -Iinclude -c loopout.c -o loopout.o
//       aarch64-linux-gnu-ar rcs libloopout.a loopout.o
// 运行依赖：libdrm.so.2（板子自带）

#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/ioctl.h>
#include <sys/mman.h>

#include <xf86drm.h>
#include <xf86drmMode.h>
#include <drm_fourcc.h>

#define CARD_DEV "/dev/dri/card0"
#define NBUF 3

/* 诊断输出：进 journal（one-kvm）或终端（独立测试） */
#define LO_DBG(fmt, ...) fprintf(stderr, "loopout: " fmt "\n", ##__VA_ARGS__)

struct rk_gem_create { uint64_t size; uint32_t flags; uint32_t handle; };
#define DRM_RK_GEM_CREATE 0x00
#define ROCKCHIP_BO_CONTIG (1u << 0)
#define DRM_IOCTL_RK_GEM_CREATE \
    DRM_IOWR(DRM_COMMAND_BASE + DRM_RK_GEM_CREATE, struct rk_gem_create)

struct lo_buf {
    uint32_t gem;
    uint32_t fb;
    void *map;
};

struct rk_gem_map_off { uint32_t handle; uint32_t pad; uint64_t offset; };
#define DRM_RK_GEM_MAP_OFFSET 0x01
#define DRM_IOCTL_RK_GEM_MAP_OFFSET \
    DRM_IOWR(DRM_COMMAND_BASE + DRM_RK_GEM_MAP_OFFSET, struct rk_gem_map_off)

static struct {
    int active;
    int dfd;
    int w, h, stride;
    size_t size;
    uint32_t fourcc;
    uint32_t conn_id, crtc_id, overlay_id, primary_id;
    int content_is_primary;
    uint32_t blob_id, black_fb;
    uint32_t o_crtc, o_fb, o_sw, o_sh, o_cw, o_ch;
    uint32_t p_crtc, p_fb, p_sw, p_sh, p_cw, p_ch;
    struct lo_buf bufs[NBUF];
    int nbuf, cur;
} g;

static int prop_id(int fd, uint32_t obj, uint32_t type, const char *name)
{
    drmModeObjectProperties *props = drmModeObjectGetProperties(fd, obj, type);
    if (!props) return 0;
    int id = 0;
    for (uint32_t i = 0; i < props->count_props; i++) {
        drmModePropertyRes *p = drmModeGetProperty(fd, props->props[i]);
        if (p) {
            if (!strcmp(p->name, name)) { id = p->prop_id; drmModeFreeProperty(p); break; }
            drmModeFreeProperty(p);
        }
    }
    drmModeFreeObjectProperties(props);
    return id;
}

int loopout_init(int w, int h, int stride, int size, unsigned int fourcc)
{
    if (g.active) return 0;
    memset(&g, 0, sizeof(g));
    g.w = w; g.h = h; g.stride = stride; g.size = (size_t)size; g.fourcc = fourcc;
    g.dfd = -1;

    int dfd = open(CARD_DEV, O_RDWR);
    if (dfd < 0) return -1;
    g.dfd = dfd;
    drmSetClientCap(dfd, DRM_CLIENT_CAP_ATOMIC, 1);
    drmSetClientCap(dfd, DRM_CLIENT_CAP_UNIVERSAL_PLANES, 1);

    drmModeRes *res = drmModeGetResources(dfd);
    if (!res) goto fail;

    drmModeConnector *conn = NULL;
    for (int i = 0; i < res->count_connectors; i++) {
        drmModeConnector *c = drmModeGetConnector(dfd, res->connectors[i]);
        if (!c) continue;
        if (c->connector_type == DRM_MODE_CONNECTOR_HDMIA &&
            c->connection == DRM_MODE_CONNECTED) { conn = c; break; }
        drmModeFreeConnector(c);
    }
    if (!conn) { drmModeFreeResources(res); goto fail; }
    g.conn_id = conn->connector_id;
    LO_DBG("connector=%u modes=%d", g.conn_id, conn->count_modes);

    drmModeModeInfo mode = conn->modes[0];
    int found = 0;
    for (int i = 0; i < conn->count_modes; i++) {
        drmModeModeInfo *m = &conn->modes[i];
        if (m->hdisplay == w && m->vdisplay == h && m->vrefresh == 60 &&
            !(m->flags & DRM_MODE_FLAG_INTERLACE)) { mode = *m; found = 1; break; }
    }
    if (!found)
        for (int i = 0; i < conn->count_modes; i++) {
            drmModeModeInfo *m = &conn->modes[i];
            if (m->hdisplay == w && m->vdisplay == h) { mode = *m; break; }
        }

    drmModeEncoder *enc = conn->encoder_id ? drmModeGetEncoder(dfd, conn->encoder_id) : NULL;
    if (enc) { g.crtc_id = enc->crtc_id; drmModeFreeEncoder(enc); }
    if (!g.crtc_id) {
        for (int i = 0; i < res->count_encoders && !g.crtc_id; i++) {
            drmModeEncoder *e = drmModeGetEncoder(dfd, res->encoders[i]);
            if (!e) continue;
            for (int j = 0; j < res->count_crtcs && !g.crtc_id; j++)
                if (e->possible_crtcs & (1 << j)) g.crtc_id = res->crtcs[j];
            drmModeFreeEncoder(e);
        }
    }
    int crtc_idx = -1;
    for (int i = 0; i < res->count_crtcs; i++)
        if (res->crtcs[i] == g.crtc_id) crtc_idx = i;
    if (!g.crtc_id || crtc_idx < 0) { drmModeFreeConnector(conn); drmModeFreeResources(res); goto fail; }

    drmModePlaneRes *pres = drmModeGetPlaneResources(dfd);
    if (!pres) { drmModeFreeConnector(conn); drmModeFreeResources(res); goto fail; }
    /* 选面：优先 primary（RK3588 只有 primary 的画面真上屏），
     * primary 不支持该格式时退回 overlay（R66 的 NV12 走这里）。 */
    uint32_t primary_fmt_id = 0, any_fmt_id = 0;
    for (uint32_t i = 0; i < pres->count_planes; i++) {
        drmModePlane *p = drmModeGetPlane(dfd, pres->planes[i]);
        if (!p) continue;
        if (p->possible_crtcs & (1 << crtc_idx)) {
            int tid = prop_id(dfd, p->plane_id, DRM_MODE_OBJECT_PLANE, "type");
            uint64_t tv = 0;
            drmModeObjectProperties *props =
                drmModeObjectGetProperties(dfd, p->plane_id, DRM_MODE_OBJECT_PLANE);
            if (props) {
                for (uint32_t k = 0; k < props->count_props; k++)
                    if ((int)props->props[k] == tid) { tv = props->prop_values[k]; break; }
                drmModeFreeObjectProperties(props);
            }
            int has_fmt = 0;
            for (uint32_t f = 0; f < p->count_formats; f++)
                if (p->formats[f] == fourcc) has_fmt = 1;
            if (tv == DRM_PLANE_TYPE_PRIMARY && !g.primary_id) g.primary_id = p->plane_id;
            if (has_fmt) {
                if (tv == DRM_PLANE_TYPE_PRIMARY) {
                    if (!primary_fmt_id) primary_fmt_id = p->plane_id;
                } else if (!any_fmt_id) {
                    any_fmt_id = p->plane_id;
                }
            }
        }
        drmModeFreePlane(p);
    }
    drmModeFreePlaneResources(pres);
    drmModeFreeConnector(conn);
    drmModeFreeResources(res);

    if (primary_fmt_id) {
        g.overlay_id = primary_fmt_id;   /* 复用字段名：这里是“内容平面” */
        g.content_is_primary = 1;
    } else if (any_fmt_id) {
        g.overlay_id = any_fmt_id;
        g.content_is_primary = 0;
    } else {
        LO_DBG("no plane supports fourcc=0x%08x", fourcc);
        goto fail;
    }
    LO_DBG("crtc=%u primary=%u content=%u is_primary=%d fourcc=0x%08x %dx%d stride=%d",
           g.crtc_id, g.primary_id, g.overlay_id, g.content_is_primary, fourcc, w, h, stride);

    for (int i = 0; i < NBUF; i++) {
        struct rk_gem_create gc;
        memset(&gc, 0, sizeof(gc));
        gc.size = g.size;
        gc.flags = ROCKCHIP_BO_CONTIG;
        if (ioctl(dfd, DRM_IOCTL_RK_GEM_CREATE, &gc) < 0) {
            LO_DBG("GEM create(%zu) failed: %s", g.size, strerror(errno));
            goto fail;
        }
        g.bufs[i].gem = gc.handle;

        struct rk_gem_map_off mo;
        memset(&mo, 0, sizeof(mo));
        mo.handle = gc.handle;
        if (ioctl(dfd, DRM_IOCTL_RK_GEM_MAP_OFFSET, &mo) < 0) {
            LO_DBG("GEM map offset failed: %s", strerror(errno));
            goto fail;
        }
        g.bufs[i].map = mmap(0, g.size, PROT_READ | PROT_WRITE, MAP_SHARED, dfd, mo.offset);
        if (g.bufs[i].map == MAP_FAILED) {
            g.bufs[i].map = NULL;
            LO_DBG("mmap(%zu) failed: %s", g.size, strerror(errno));
            goto fail;
        }

        if (fourcc == DRM_FORMAT_NV12) {
            uint32_t handles[2] = { gc.handle, gc.handle };
            uint32_t pitches[2] = { (uint32_t)stride, (uint32_t)stride };
            uint32_t offsets[2] = { 0, (uint32_t)stride * (uint32_t)h };
            if (drmModeAddFB2(dfd, w, h, DRM_FORMAT_NV12, handles, pitches, offsets,
                              &g.bufs[i].fb, 0) < 0) {
                LO_DBG("AddFB2 NV12 failed: %s", strerror(errno));
                goto fail;
            }
        } else {
            uint32_t handles[1] = { gc.handle };
            uint32_t pitches[1] = { (uint32_t)stride };
            uint32_t offsets[1] = { 0 };
            if (drmModeAddFB2(dfd, w, h, fourcc, handles, pitches, offsets,
                              &g.bufs[i].fb, 0) < 0) {
                LO_DBG("AddFB2 fourcc=0x%08x failed: %s", fourcc, strerror(errno));
                goto fail;
            }
        }
    }
    g.nbuf = NBUF;

    /* primary 黑底（XR24）：只有内容走 overlay 时才需要（R66） */
    if (!g.content_is_primary && g.primary_id && g.primary_id != g.overlay_id) {
        struct drm_mode_create_dumb cd;
        memset(&cd, 0, sizeof(cd));
        cd.width = w; cd.height = h; cd.bpp = 32;
        if (ioctl(dfd, DRM_IOCTL_MODE_CREATE_DUMB, &cd) == 0) {
            struct drm_mode_map_dumb md;
            memset(&md, 0, sizeof(md)); md.handle = cd.handle;
            if (ioctl(dfd, DRM_IOCTL_MODE_MAP_DUMB, &md) == 0) {
                void *m = mmap(0, cd.size, PROT_READ | PROT_WRITE, MAP_SHARED, dfd, md.offset);
                if (m != MAP_FAILED) { memset(m, 0, cd.size); munmap(m, cd.size); }
                drmModeAddFB(dfd, w, h, 24, 32, cd.pitch, cd.handle, &g.black_fb);
            }
        }
    }

    int c_crtc = prop_id(dfd, g.conn_id, DRM_MODE_OBJECT_CONNECTOR, "CRTC_ID");
    int k_mode = prop_id(dfd, g.crtc_id, DRM_MODE_OBJECT_CRTC, "MODE_ID");
    int k_act  = prop_id(dfd, g.crtc_id, DRM_MODE_OBJECT_CRTC, "ACTIVE");
    g.o_crtc = prop_id(dfd, g.overlay_id, DRM_MODE_OBJECT_PLANE, "CRTC_ID");
    g.o_fb   = prop_id(dfd, g.overlay_id, DRM_MODE_OBJECT_PLANE, "FB_ID");
    g.o_sw   = prop_id(dfd, g.overlay_id, DRM_MODE_OBJECT_PLANE, "SRC_W");
    g.o_sh   = prop_id(dfd, g.overlay_id, DRM_MODE_OBJECT_PLANE, "SRC_H");
    g.o_cw   = prop_id(dfd, g.overlay_id, DRM_MODE_OBJECT_PLANE, "CRTC_W");
    g.o_ch   = prop_id(dfd, g.overlay_id, DRM_MODE_OBJECT_PLANE, "CRTC_H");
    if (!c_crtc || !k_mode || !k_act || !g.o_crtc || !g.o_fb) goto fail;

    if (drmModeCreatePropertyBlob(dfd, &mode, sizeof(mode), &g.blob_id) < 0) goto fail;

    drmModeAtomicReq *rq = drmModeAtomicAlloc();
    drmModeAtomicAddProperty(rq, g.conn_id, c_crtc, g.crtc_id);
    drmModeAtomicAddProperty(rq, g.crtc_id, k_mode, g.blob_id);
    drmModeAtomicAddProperty(rq, g.crtc_id, k_act, 1);
    drmModeAtomicAddProperty(rq, g.overlay_id, g.o_crtc, g.crtc_id);
    drmModeAtomicAddProperty(rq, g.overlay_id, g.o_fb, g.bufs[0].fb);
    drmModeAtomicAddProperty(rq, g.overlay_id, g.o_sw, (uint64_t)w << 16);
    drmModeAtomicAddProperty(rq, g.overlay_id, g.o_sh, (uint64_t)h << 16);
    drmModeAtomicAddProperty(rq, g.overlay_id, g.o_cw, mode.hdisplay);
    drmModeAtomicAddProperty(rq, g.overlay_id, g.o_ch, mode.vdisplay);
    if (g.black_fb) {
        g.p_crtc = prop_id(dfd, g.primary_id, DRM_MODE_OBJECT_PLANE, "CRTC_ID");
        g.p_fb   = prop_id(dfd, g.primary_id, DRM_MODE_OBJECT_PLANE, "FB_ID");
        g.p_sw   = prop_id(dfd, g.primary_id, DRM_MODE_OBJECT_PLANE, "SRC_W");
        g.p_sh   = prop_id(dfd, g.primary_id, DRM_MODE_OBJECT_PLANE, "SRC_H");
        g.p_cw   = prop_id(dfd, g.primary_id, DRM_MODE_OBJECT_PLANE, "CRTC_W");
        g.p_ch   = prop_id(dfd, g.primary_id, DRM_MODE_OBJECT_PLANE, "CRTC_H");
        drmModeAtomicAddProperty(rq, g.primary_id, g.p_crtc, g.crtc_id);
        drmModeAtomicAddProperty(rq, g.primary_id, g.p_fb, g.black_fb);
        drmModeAtomicAddProperty(rq, g.primary_id, g.p_sw, (uint64_t)w << 16);
        drmModeAtomicAddProperty(rq, g.primary_id, g.p_sh, (uint64_t)h << 16);
        drmModeAtomicAddProperty(rq, g.primary_id, g.p_cw, mode.hdisplay);
        drmModeAtomicAddProperty(rq, g.primary_id, g.p_ch, mode.vdisplay);
    }
    int rc = drmModeAtomicCommit(dfd, rq, DRM_MODE_ATOMIC_ALLOW_MODESET, NULL);
    drmModeAtomicFree(rq);
    if (rc < 0) {
        LO_DBG("modeset commit failed: %s", strerror(errno));
        goto fail;
    }
    LO_DBG("modeset ok: %dx%d fourcc=0x%08x", mode.hdisplay, mode.vdisplay, fourcc);

    g.cur = 1;
    g.active = 1;
    return 0;

fail:
    if (g.dfd >= 0) close(g.dfd);
    g.dfd = -1;
    g.active = 0;
    return -1;
}

int loopout_submit(const void *frame)
{
    if (!g.active || !frame) return -1;
    struct lo_buf *b = &g.bufs[g.cur];
    if (!b->map) return -1;

    size_t ysz = (size_t)g.stride * (size_t)g.h;

    /* CPU 拷贝：调用方的采集帧 -> GEM 扫描缓冲（NV12 / RGB888） */
    if (g.fourcc == DRM_FORMAT_NV12) {
        size_t uvsz = ysz / 2;
        if (ysz + uvsz > g.size) uvsz = g.size - ysz;
        memcpy(b->map, frame, ysz);
        memcpy((uint8_t *)b->map + ysz, (const uint8_t *)frame + ysz, uvsz);
    } else {
        size_t n = ysz < g.size ? ysz : g.size;
        memcpy(b->map, frame, n);
    }

    /* 原子翻页（非阻塞；上一帧还没扫描完就跳过这次提交） */
    drmModeAtomicReq *rq = drmModeAtomicAlloc();
    if (!rq) return -1;
    drmModeAtomicAddProperty(rq, g.overlay_id, g.o_fb, b->fb);
    int rc = drmModeAtomicCommit(g.dfd, rq, DRM_MODE_ATOMIC_NONBLOCK, NULL);
    drmModeAtomicFree(rq);
    if (rc < 0 && errno != EAGAIN) return -1;

    g.cur = (g.cur + 1) % g.nbuf;
    return 0;
}

void loopout_close(void)
{
    if (g.dfd >= 0) close(g.dfd);
    g.dfd = -1;
    g.active = 0;
}
