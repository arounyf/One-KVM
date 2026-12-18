// loopout.c — one-kvm 内嵌 HDMI 环出引擎（C 部分）
//
// 两种模式：
//   1) 拷贝模式（传统）：loopout_init() 自建 GEM 缓冲，调用方 loopout_submit(frame)
//      把采集帧 memcpy 进 GEM，再原子翻页。
//   2) 零拷贝模式：loopout_init_dmabuf() 自建 GEM 缓冲并把 dmabuf fd 交还调用方，
//      调用方用 V4L2_MEMORY_DMABUF 直接把采集写进这些 GEM；每帧只需
//      loopout_submit_index(index) 原子翻页，不再拷贝像素。
//
// 为什么必须用自己分配的 GEM：R66 的 VOP 不认导入缓冲的 NV12（纯绿），
// 原厂 JetKVM 也是用自己分配的 GEM（framebuffer imported=no）。
//
// 平台差异（已实测）：
//   - R66（RK3566 VOP）：primary 不支持 NV12，选 overlay（Esmart），primary 铺黑底。
//   - AIoT-3588A（RK3588 VOP2）：primary（Esmart1-win0）支持 NV12 / RGB888，
//     优先 primary，内容直接走 primary。
//
// 健壮性：
//   - 每次初始化成功分配一个 generation，提交/关闭都带 generation 校验，
//     不会误关另一个 CaptureStream 正在使用的引擎；
//   - HDMI 输出暂时没有 EDID（连接器 modes 为空）但 CRTC 仍在输出时，复用
//     当前 CRTC 的 mode，只更新平面，不重复 modeset；
//   - 失败原因通过 loopout_last_error() 返回给调用方打日志。
//
// 编译：aarch64-linux-gnu-gcc -O2 -fPIC -Iinclude -c loopout.c -o loopout.o
//       aarch64-linux-gnu-ar rcs libloopout.a loopout.o
// 运行依赖：libdrm.so.2（板子自带）

#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdarg.h>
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
#define COPY_NBUF 3
#define MAX_NBUF 16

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

static pthread_mutex_t g_lock = PTHREAD_MUTEX_INITIALIZER;

static struct {
    int active;
    int dfd;
    int w, h, stride;
    size_t size;
    uint32_t fourcc;
    uint32_t conn_id, crtc_id, overlay_id, primary_id;
    int content_is_primary;
    uint32_t blob_id, black_fb;
    uint32_t o_crtc, o_fb, o_sw, o_sh, o_cw, o_ch, o_sx, o_sy, o_cx, o_cy;
    uint32_t p_crtc, p_fb, p_sw, p_sh, p_cw, p_ch;
    struct lo_buf bufs[MAX_NBUF];
    int nbuf;
    int cur;
    uint64_t gen;
} g;

static uint64_t g_gen_counter;
static char g_last_error[256];

static void set_error(const char *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(g_last_error, sizeof(g_last_error), fmt, ap);
    va_end(ap);
}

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

static int mode_equal(const drmModeModeInfo *a, const drmModeModeInfo *b)
{
    return a->clock == b->clock &&
           a->hdisplay == b->hdisplay &&
           a->hsync_start == b->hsync_start &&
           a->hsync_end == b->hsync_end &&
           a->htotal == b->htotal &&
           a->vdisplay == b->vdisplay &&
           a->vsync_start == b->vsync_start &&
           a->vsync_end == b->vsync_end &&
           a->vtotal == b->vtotal &&
           a->flags == b->flags;
}

static void cleanup_locked(void)
{
    if (g.dfd >= 0) {
        for (int i = 0; i < g.nbuf && i < MAX_NBUF; i++) {
            if (g.bufs[i].map) munmap(g.bufs[i].map, g.size);
            if (g.bufs[i].fb) drmModeRmFB(g.dfd, g.bufs[i].fb);
            g.bufs[i].map = NULL;
            g.bufs[i].fb = 0;
            g.bufs[i].gem = 0;
        }
        if (g.black_fb) drmModeRmFB(g.dfd, g.black_fb);
        if (g.blob_id) drmModeDestroyPropertyBlob(g.dfd, g.blob_id);
        close(g.dfd);
    }
    memset(&g, 0, sizeof(g));
    g.dfd = -1;
    g.active = 0;
    g.gen = 0;
}

/* 公共初始化：打开 DRM、选 connector/crtc/平面、分配 nbuf 个 GEM+FB，
 * export_dmabuf=1 时导出 fd 到 fds_out（每个缓冲一个，失败时全部置 -1）。
 * 调用方需持有 g_lock，且 g.active == 0。 */
static int setup_locked(int w, int h, int stride, int size, unsigned int fourcc,
                        int nbuf, int export_dmabuf, int *fds_out)
{
    if (g.active) {
        set_error("loop-out engine already active");
        return -EBUSY;
    }
    memset(&g, 0, sizeof(g));
    g.dfd = -1;
    g.w = w; g.h = h; g.stride = stride; g.size = (size_t)size; g.fourcc = fourcc;
    if (nbuf <= 0 || nbuf > MAX_NBUF) {
        set_error("invalid buffer count %d", nbuf);
        return -EINVAL;
    }

    int ret = -EIO;
    int exported = 0;
    int dfd = -1;
    drmModeRes *res = NULL;
    drmModeConnector *conn = NULL;
    drmModePlaneRes *pres = NULL;
    drmModeCrtc *cur_crtc = NULL;

    dfd = open(CARD_DEV, O_RDWR | O_CLOEXEC);
    if (dfd < 0) {
        set_error("open %s failed: %s", CARD_DEV, strerror(errno));
        return -errno;
    }
    g.dfd = dfd;
    if (drmSetClientCap(dfd, DRM_CLIENT_CAP_ATOMIC, 1) < 0) {
        set_error("DRM atomic API not supported");
        ret = -EINVAL;
        goto fail;
    }
    if (drmSetClientCap(dfd, DRM_CLIENT_CAP_UNIVERSAL_PLANES, 1) < 0) {
        set_error("DRM universal planes not supported");
        ret = -EINVAL;
        goto fail;
    }

    res = drmModeGetResources(dfd);
    if (!res) {
        set_error("drmModeGetResources failed: %s", strerror(errno));
        goto fail;
    }

    for (int i = 0; i < res->count_connectors; i++) {
        drmModeConnector *c = drmModeGetConnector(dfd, res->connectors[i]);
        if (!c) continue;
        if (c->connector_type == DRM_MODE_CONNECTOR_HDMIA &&
            c->connection == DRM_MODE_CONNECTED) { conn = c; break; }
        drmModeFreeConnector(c);
    }
    if (!conn) {
        set_error("no connected HDMI-A connector");
        ret = -ENODEV;
        goto fail;
    }
    g.conn_id = conn->connector_id;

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
    if (!g.crtc_id || crtc_idx < 0) {
        set_error("no usable CRTC for HDMI connector");
        ret = -ENODEV;
        goto fail;
    }

    /* 当前 CRTC 状态：用于判断是否已经是目标模式，以及 EDID 暂时不可用时回退。 */
    cur_crtc = drmModeGetCrtc(dfd, g.crtc_id);

    drmModeModeInfo mode;
    memset(&mode, 0, sizeof(mode));
    int have_mode = 0;
    if (conn->count_modes > 0) {
        mode = conn->modes[0]; /* preferred */
        for (int i = 0; i < conn->count_modes; i++) {
            drmModeModeInfo *m = &conn->modes[i];
            if (m->hdisplay == w && m->vdisplay == h && m->vrefresh == 60 &&
                !(m->flags & DRM_MODE_FLAG_INTERLACE)) { mode = *m; have_mode = 1; break; }
        }
        if (!have_mode) {
            for (int i = 0; i < conn->count_modes; i++) {
                drmModeModeInfo *m = &conn->modes[i];
                if (m->hdisplay == w && m->vdisplay == h) { mode = *m; break; }
            }
            have_mode = 1;
        }
    } else if (cur_crtc && cur_crtc->mode_valid) {
        /* HDMI sink 的 EDID 暂时读不到（热插拔/对端重启）时，CRTC 上已有模式仍可继续用。
         * 参考：drmModeConnector 的 modes 柔性数组在 count_modes==0 时不能解引用 modes[0]。 */
        mode = cur_crtc->mode;
        have_mode = 1;
    }
    if (!have_mode || mode.hdisplay == 0 || mode.vdisplay == 0) {
        set_error("HDMI connector has no modes (EDID missing?)");
        ret = -ENOENT;
        goto fail;
    }

    pres = drmModeGetPlaneResources(dfd);
    if (!pres) {
        set_error("drmModeGetPlaneResources failed: %s", strerror(errno));
        goto fail;
    }
    /* 选面：优先 primary（RK3588 VOP2 primary 支持 NV12/RGB888，且只有 primary 的画面真上屏），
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
    if (primary_fmt_id) {
        g.overlay_id = primary_fmt_id;
        g.content_is_primary = 1;
    } else if (any_fmt_id) {
        g.overlay_id = any_fmt_id;
        g.content_is_primary = 0;
    } else {
        set_error("no DRM plane supports fourcc 0x%08x", fourcc);
        ret = -ENODEV;
        goto fail;
    }

    if (size <= 0) {
        set_error("invalid buffer size %d", size);
        ret = -EINVAL;
        goto fail;
    }

    for (int i = 0; i < nbuf; i++) {
        struct rk_gem_create gc;
        memset(&gc, 0, sizeof(gc));
        gc.size = g.size;
        gc.flags = ROCKCHIP_BO_CONTIG;
        if (ioctl(dfd, DRM_IOCTL_RK_GEM_CREATE, &gc) < 0) {
            set_error("RK_GEM_CREATE(%d x %zu) failed: %s", i, g.size, strerror(errno));
            goto fail;
        }
        g.bufs[i].gem = gc.handle;
        g.nbuf = i + 1;

        struct rk_gem_map_off mo;
        memset(&mo, 0, sizeof(mo));
        mo.handle = gc.handle;
        if (ioctl(dfd, DRM_IOCTL_RK_GEM_MAP_OFFSET, &mo) < 0) {
            set_error("RK_GEM_MAP_OFFSET(%d) failed: %s", i, strerror(errno));
            goto fail;
        }
        g.bufs[i].map = mmap(0, g.size, PROT_READ | PROT_WRITE, MAP_SHARED, dfd, mo.offset);
        if (g.bufs[i].map == MAP_FAILED) {
            g.bufs[i].map = NULL;
            set_error("mmap GEM buffer %d failed: %s", i, strerror(errno));
            goto fail;
        }

        if (fourcc == DRM_FORMAT_NV12) {
            uint32_t handles[4] = { gc.handle, gc.handle, 0, 0 };
            uint32_t pitches[4] = { (uint32_t)stride, (uint32_t)stride, 0, 0 };
            uint32_t offsets[4] = { 0, (uint32_t)stride * (uint32_t)h, 0, 0 };
            if (drmModeAddFB2(dfd, w, h, DRM_FORMAT_NV12, handles, pitches, offsets,
                              &g.bufs[i].fb, 0) < 0) {
                set_error("drmModeAddFB2(NV12 %dx%d stride=%d size=%zu) failed: %s",
                          w, h, stride, g.size, strerror(errno));
                goto fail;
            }
        } else {
            uint32_t handles[4] = { gc.handle, 0, 0, 0 };
            uint32_t pitches[4] = { (uint32_t)stride, 0, 0, 0 };
            uint32_t offsets[4] = { 0, 0, 0, 0 };
            if (drmModeAddFB2(dfd, w, h, fourcc, handles, pitches, offsets,
                              &g.bufs[i].fb, 0) < 0) {
                set_error("drmModeAddFB2(0x%08x %dx%d stride=%d) failed: %s",
                          fourcc, w, h, stride, strerror(errno));
                goto fail;
            }
        }
        if (export_dmabuf) {
            int fd = -1;
            if (drmPrimeHandleToFD(dfd, gc.handle, DRM_CLOEXEC, &fd) < 0) {
                set_error("drmPrimeHandleToFD(%d) failed: %s", i, strerror(errno));
                goto fail;
            }
            fds_out[i] = fd;
            exported++;
        }
    }

    /* primary 黑底（XR24）：只有内容走 overlay 时才需要（R66） */
    if (!g.content_is_primary && g.primary_id && g.primary_id != g.overlay_id) {
        struct drm_mode_create_dumb cd;
        memset(&cd, 0, sizeof(cd));
        cd.width = mode.hdisplay; cd.height = mode.vdisplay; cd.bpp = 32;
        if (ioctl(dfd, DRM_IOCTL_MODE_CREATE_DUMB, &cd) == 0) {
            struct drm_mode_map_dumb md;
            memset(&md, 0, sizeof(md)); md.handle = cd.handle;
            if (ioctl(dfd, DRM_IOCTL_MODE_MAP_DUMB, &md) == 0) {
                void *m = mmap(0, cd.size, PROT_READ | PROT_WRITE, MAP_SHARED, dfd, md.offset);
                if (m != MAP_FAILED) { memset(m, 0, cd.size); munmap(m, cd.size); }
                drmModeAddFB(dfd, cd.width, cd.height, 24, 32, cd.pitch, cd.handle, &g.black_fb);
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
    g.o_sx   = prop_id(dfd, g.overlay_id, DRM_MODE_OBJECT_PLANE, "SRC_X");
    g.o_sy   = prop_id(dfd, g.overlay_id, DRM_MODE_OBJECT_PLANE, "SRC_Y");
    g.o_cx   = prop_id(dfd, g.overlay_id, DRM_MODE_OBJECT_PLANE, "CRTC_X");
    g.o_cy   = prop_id(dfd, g.overlay_id, DRM_MODE_OBJECT_PLANE, "CRTC_Y");
    if (!g.o_crtc || !g.o_fb || !g.o_sw || !g.o_sh || !g.o_cw || !g.o_ch) {
        set_error("DRM plane %u missing required properties", g.overlay_id);
        ret = -EINVAL;
        goto fail;
    }

    int crtc_active_same_mode = cur_crtc && cur_crtc->mode_valid &&
                                mode_equal(&cur_crtc->mode, &mode);
    int need_modeset = !crtc_active_same_mode;

    if (need_modeset) {
        if (!c_crtc || !k_mode || !k_act) {
            set_error("CRTC/connector missing atomic mode properties");
            ret = -EINVAL;
            goto fail;
        }
        if (drmModeCreatePropertyBlob(dfd, &mode, sizeof(mode), &g.blob_id) < 0) {
            set_error("drmModeCreatePropertyBlob failed: %s", strerror(errno));
            goto fail;
        }
    }

    drmModeAtomicReq *rq = drmModeAtomicAlloc();
    if (!rq) {
        set_error("drmModeAtomicAlloc failed");
        goto fail;
    }
    if (need_modeset) {
        drmModeAtomicAddProperty(rq, g.conn_id, c_crtc, g.crtc_id);
        drmModeAtomicAddProperty(rq, g.crtc_id, k_mode, g.blob_id);
        drmModeAtomicAddProperty(rq, g.crtc_id, k_act, 1);
    }
    drmModeAtomicAddProperty(rq, g.overlay_id, g.o_crtc, g.crtc_id);
    drmModeAtomicAddProperty(rq, g.overlay_id, g.o_fb, g.bufs[0].fb);
    if (g.o_sx) drmModeAtomicAddProperty(rq, g.overlay_id, g.o_sx, 0);
    if (g.o_sy) drmModeAtomicAddProperty(rq, g.overlay_id, g.o_sy, 0);
    if (g.o_cx) drmModeAtomicAddProperty(rq, g.overlay_id, g.o_cx, 0);
    if (g.o_cy) drmModeAtomicAddProperty(rq, g.overlay_id, g.o_cy, 0);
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
        drmModeAtomicAddProperty(rq, g.primary_id, g.p_sw, (uint64_t)mode.hdisplay << 16);
        drmModeAtomicAddProperty(rq, g.primary_id, g.p_sh, (uint64_t)mode.vdisplay << 16);
        drmModeAtomicAddProperty(rq, g.primary_id, g.p_cw, mode.hdisplay);
        drmModeAtomicAddProperty(rq, g.primary_id, g.p_ch, mode.vdisplay);
    }
    int rc = drmModeAtomicCommit(dfd, rq, need_modeset ? DRM_MODE_ATOMIC_ALLOW_MODESET : 0, NULL);
    drmModeAtomicFree(rq);
    if (rc < 0) {
        set_error("drmModeAtomicCommit(%s) failed: %s",
                  need_modeset ? "modeset" : "plane-only", strerror(errno));
        goto fail;
    }

    drmModeFreeCrtc(cur_crtc);
    drmModeFreePlaneResources(pres);
    drmModeFreeConnector(conn);
    drmModeFreeResources(res);

    g.cur = 1;
    g.active = 1;
    g.gen = ++g_gen_counter;
    if (g.gen == 0) g.gen = ++g_gen_counter;
    g_last_error[0] = '\0';
    return 0;

fail:
    if (fds_out && export_dmabuf) {
        for (int i = 0; i < exported; i++) {
            if (fds_out[i] >= 0) close(fds_out[i]);
            fds_out[i] = -1;
        }
    }
    if (cur_crtc) drmModeFreeCrtc(cur_crtc);
    if (pres) drmModeFreePlaneResources(pres);
    if (conn) drmModeFreeConnector(conn);
    if (res) drmModeFreeResources(res);
    cleanup_locked();
    return ret;
}

int loopout_init(int w, int h, int stride, int size, unsigned int fourcc)
{
    pthread_mutex_lock(&g_lock);
    int rc = setup_locked(w, h, stride, size, fourcc, COPY_NBUF, 0, NULL);
    pthread_mutex_unlock(&g_lock);
    return rc;
}

int loopout_init_dmabuf(int w, int h, int stride, int size, unsigned int fourcc,
                        int nbuf, int *fds_out)
{
    if (!fds_out) return -EINVAL;
    for (int i = 0; i < nbuf && i < MAX_NBUF; i++) fds_out[i] = -1;
    pthread_mutex_lock(&g_lock);
    int rc = setup_locked(w, h, stride, size, fourcc, nbuf, 1, fds_out);
    pthread_mutex_unlock(&g_lock);
    return rc;
}

uint64_t loopout_generation(void)
{
    pthread_mutex_lock(&g_lock);
    uint64_t gen = g.active ? g.gen : 0;
    pthread_mutex_unlock(&g_lock);
    return gen;
}

const char *loopout_last_error(void)
{
    return g_last_error;
}

/* 拷贝模式：CPU memcpy *frame -> GEM 缓冲，再翻页 */
int loopout_submit(const void *frame)
{
    pthread_mutex_lock(&g_lock);
    if (!g.active || !frame) {
        pthread_mutex_unlock(&g_lock);
        return -1;
    }
    struct lo_buf *b = &g.bufs[g.cur];
    if (!b->map) {
        pthread_mutex_unlock(&g_lock);
        return -1;
    }

    size_t ysz = (size_t)g.stride * (size_t)g.h;

    if (g.fourcc == DRM_FORMAT_NV12) {
        size_t uvsz = ysz / 2;
        if (ysz + uvsz > g.size) uvsz = g.size - ysz;
        memcpy(b->map, frame, ysz);
        memcpy((uint8_t *)b->map + ysz, (const uint8_t *)frame + ysz, uvsz);
    } else {
        size_t n = ysz < g.size ? ysz : g.size;
        memcpy(b->map, frame, n);
    }

    drmModeAtomicReq *rq = drmModeAtomicAlloc();
    if (!rq) {
        pthread_mutex_unlock(&g_lock);
        return -1;
    }
    drmModeAtomicAddProperty(rq, g.overlay_id, g.o_fb, b->fb);
    int rc = drmModeAtomicCommit(g.dfd, rq, DRM_MODE_ATOMIC_NONBLOCK, NULL);
    drmModeAtomicFree(rq);
    if (rc < 0 && errno != EAGAIN) {
        pthread_mutex_unlock(&g_lock);
        return -1;
    }

    g.cur = (g.cur + 1) % g.nbuf;
    pthread_mutex_unlock(&g_lock);
    return 0;
}

/* 零拷贝模式：采集已经直接写入 bufs[index] 的 GEM，这里只做原子翻页 */
int loopout_submit_index(int index)
{
    pthread_mutex_lock(&g_lock);
    if (!g.active || index < 0 || index >= g.nbuf) {
        pthread_mutex_unlock(&g_lock);
        return -1;
    }
    struct lo_buf *b = &g.bufs[index];
    if (!b->fb) {
        pthread_mutex_unlock(&g_lock);
        return -1;
    }

    drmModeAtomicReq *rq = drmModeAtomicAlloc();
    if (!rq) {
        pthread_mutex_unlock(&g_lock);
        return -1;
    }
    drmModeAtomicAddProperty(rq, g.overlay_id, g.o_fb, b->fb);
    int rc = drmModeAtomicCommit(g.dfd, rq, DRM_MODE_ATOMIC_NONBLOCK, NULL);
    drmModeAtomicFree(rq);
    if (rc < 0 && errno != EAGAIN) {
        pthread_mutex_unlock(&g_lock);
        return -1;
    }
    g.cur = index;
    pthread_mutex_unlock(&g_lock);
    return 0;
}

const void *loopout_buffer_ptr(int index)
{
    pthread_mutex_lock(&g_lock);
    const void *ptr = NULL;
    if (g.active && index >= 0 && index < g.nbuf) ptr = g.bufs[index].map;
    pthread_mutex_unlock(&g_lock);
    return ptr;
}

int loopout_buffer_size(void)
{
    pthread_mutex_lock(&g_lock);
    int size = g.active ? (int)g.size : 0;
    pthread_mutex_unlock(&g_lock);
    return size;
}

void loopout_close_generation(uint64_t gen)
{
    pthread_mutex_lock(&g_lock);
    if (g.active && (gen == 0 || g.gen == gen)) {
        cleanup_locked();
    }
    pthread_mutex_unlock(&g_lock);
}

void loopout_close(void)
{
    loopout_close_generation(0);
}
