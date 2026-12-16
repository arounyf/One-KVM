// r66loop2.c - R66 环出 v2：按原厂 JetKVM 的方式
//   DRM GEM (rockchip) 分配 NV12 -> PRIME 导出 dmabuf -> V4L2 DMABUF 采集
//   -> 同一个 GEM handle 注册成 DRM framebuffer -> Esmart overlay 上屏
//   同时给 primary 平面一个 XR24 黑底（原厂也这么做）
//
// 编译： gcc -O2 -I/usr/include/libdrm -o r66loop2 r66loop2.c -ldrm
// 运行： ./r66loop2 [-t 秒]
//
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <linux/videodev2.h>

#include <xf86drm.h>
#include <xf86drmMode.h>
#include <drm_fourcc.h>

#define VIDEO_DEV "/dev/video0"
#define CARD_DEV  "/dev/dri/card0"
#define NBUF 4

/* rockchip GEM UAPI */
struct rk_gem_create { uint64_t size; uint32_t flags; uint32_t handle; };
struct rk_gem_map_off { uint32_t handle; uint32_t pad; uint64_t offset; };
#define DRM_RK_GEM_CREATE      0x00
#define DRM_RK_GEM_MAP_OFFSET  0x01
#define ROCKCHIP_BO_CONTIG     (1u << 0)
#define ROCKCHIP_BO_CACHABLE   (1u << 1)
#define ROCKCHIP_BO_WC         (1u << 2)
#define DRM_IOCTL_RK_GEM_CREATE \
    DRM_IOWR(DRM_COMMAND_BASE + DRM_RK_GEM_CREATE, struct rk_gem_create)
#define DRM_IOCTL_RK_GEM_MAP_OFFSET \
    DRM_IOWR(DRM_COMMAND_BASE + DRM_RK_GEM_MAP_OFFSET, struct rk_gem_map_off)

static volatile int g_stop = 0;
static void on_sig(int s) { (void)s; g_stop = 1; }

struct sbuf {
    uint32_t gem;
    int dmabuf_fd;
    uint32_t fb;
    void *map;
    size_t map_len;
};

static int prop_id(int fd, uint32_t obj, uint32_t obj_type, const char *name)
{
    drmModeObjectProperties *props = drmModeObjectGetProperties(fd, obj, obj_type);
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

int main(int argc, char **argv)
{
    int run_secs = 30;
    int opt;
    while ((opt = getopt(argc, argv, "t:")) != -1) {
        if (opt == 't') run_secs = atoi(optarg);
        else { fprintf(stderr, "usage: %s [-t seconds]\n", argv[0]); return 1; }
    }
    setvbuf(stdout, NULL, _IOLBF, 0);
    signal(SIGINT, on_sig);
    signal(SIGTERM, on_sig);

    /* ---------- V4L2 format ---------- */
    int vfd = open(VIDEO_DEV, O_RDWR | O_NONBLOCK);
    if (vfd < 0) { perror("open video"); return 1; }

    struct v4l2_capability cap;
    memset(&cap, 0, sizeof(cap));
    if (ioctl(vfd, VIDIOC_QUERYCAP, &cap) < 0) { perror("QUERYCAP"); return 1; }
    int mplane = (cap.capabilities & V4L2_CAP_VIDEO_CAPTURE_MPLANE) != 0;

    struct v4l2_format fmt;
    memset(&fmt, 0, sizeof(fmt));
    fmt.type = mplane ? V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE : V4L2_BUF_TYPE_VIDEO_CAPTURE;
    fmt.fmt.pix_mp.width = 1920;
    fmt.fmt.pix_mp.height = 1080;
    fmt.fmt.pix_mp.pixelformat = V4L2_PIX_FMT_NV12;
    fmt.fmt.pix_mp.field = V4L2_FIELD_NONE;
    fmt.fmt.pix_mp.num_planes = 1;
    if (ioctl(vfd, VIDIOC_S_FMT, &fmt) < 0) { perror("S_FMT"); return 1; }
    int w = fmt.fmt.pix_mp.width, h = fmt.fmt.pix_mp.height;
    uint32_t stride = fmt.fmt.pix_mp.plane_fmt[0].bytesperline;
    uint32_t sizeimage = fmt.fmt.pix_mp.plane_fmt[0].sizeimage;
    if (!stride) stride = w;
    printf("capture: %dx%d NV12 stride=%u sizeimage=%u\n", w, h, stride, sizeimage);

    /* ---------- DRM ---------- */
    int dfd = open(CARD_DEV, O_RDWR);
    if (dfd < 0) { perror("open card0"); return 1; }
    drmSetClientCap(dfd, DRM_CLIENT_CAP_ATOMIC, 1);
    drmSetClientCap(dfd, DRM_CLIENT_CAP_UNIVERSAL_PLANES, 1);

    drmModeRes *res = drmModeGetResources(dfd);
    if (!res) { perror("GetResources"); return 1; }

    drmModeConnector *conn = NULL;
    for (int i = 0; i < res->count_connectors; i++) {
        drmModeConnector *c = drmModeGetConnector(dfd, res->connectors[i]);
        if (!c) continue;
        if (c->connector_type == DRM_MODE_CONNECTOR_HDMIA &&
            c->connection == DRM_MODE_CONNECTED) { conn = c; break; }
        drmModeFreeConnector(c);
    }
    if (!conn) { fprintf(stderr, "no connected HDMI-A\n"); return 1; }

    drmModeModeInfo mode = conn->modes[0];
    int found = 0;
    for (int i = 0; i < conn->count_modes; i++)
        if (conn->modes[i].hdisplay == w && conn->modes[i].vdisplay == h &&
            conn->modes[i].vrefresh == 60 && !(conn->modes[i].flags & DRM_MODE_FLAG_INTERLACE)) {
            mode = conn->modes[i]; found = 1; break;
        }
    if (!found)
        for (int i = 0; i < conn->count_modes; i++)
            if (conn->modes[i].hdisplay == w && conn->modes[i].vdisplay == h) {
                mode = conn->modes[i]; break;
            }
    printf("connector %u, mode %dx%d@%d%s\n", conn->connector_id,
           mode.hdisplay, mode.vdisplay, mode.vrefresh,
           (mode.flags & DRM_MODE_FLAG_INTERLACE) ? "i" : "p");

    uint32_t crtc_id = 0;
    drmModeEncoder *enc = conn->encoder_id ? drmModeGetEncoder(dfd, conn->encoder_id) : NULL;
    if (enc) { crtc_id = enc->crtc_id; drmModeFreeEncoder(enc); }
    if (!crtc_id) {
        for (int i = 0; i < res->count_encoders && !crtc_id; i++) {
            drmModeEncoder *e = drmModeGetEncoder(dfd, res->encoders[i]);
            if (!e) continue;
            for (int j = 0; j < res->count_crtcs && !crtc_id; j++)
                if (e->possible_crtcs & (1 << j)) crtc_id = res->crtcs[j];
            drmModeFreeEncoder(e);
        }
    }
    if (!crtc_id) { fprintf(stderr, "no crtc\n"); return 1; }
    int crtc_idx = -1;
    for (int i = 0; i < res->count_crtcs; i++)
        if (res->crtcs[i] == crtc_id) crtc_idx = i;

    drmModePlaneRes *pres = drmModeGetPlaneResources(dfd);
    uint32_t overlay_id = 0, primary_id = 0;
    for (uint32_t i = 0; i < pres->count_planes; i++) {
        drmModePlane *p = drmModeGetPlane(dfd, pres->planes[i]);
        if (!p) continue;
        if (crtc_idx >= 0 && (p->possible_crtcs & (1 << crtc_idx))) {
            int tid = prop_id(dfd, p->plane_id, DRM_MODE_OBJECT_PLANE, "type");
            uint64_t tv = 0;
            drmModeObjectProperties *props =
                drmModeObjectGetProperties(dfd, p->plane_id, DRM_MODE_OBJECT_PLANE);
            if (props) {
                for (uint32_t k = 0; k < props->count_props; k++)
                    if ((int)props->props[k] == tid) { tv = props->prop_values[k]; break; }
                drmModeFreeObjectProperties(props);
            }
            int nv12 = 0;
            for (uint32_t f = 0; f < p->count_formats; f++)
                if (p->formats[f] == DRM_FORMAT_NV12) nv12 = 1;
            printf("plane %u type=%llu nv12=%d\n", p->plane_id,
                   (unsigned long long)tv, nv12);
            if (tv == DRM_PLANE_TYPE_PRIMARY && !primary_id) primary_id = p->plane_id;
            if (nv12 && tv != DRM_PLANE_TYPE_PRIMARY && !overlay_id) overlay_id = p->plane_id;
        }
        drmModeFreePlane(p);
    }
    if (!overlay_id) { fprintf(stderr, "no NV12 overlay plane\n"); return 1; }
    printf("overlay plane %u, primary plane %u\n", overlay_id, primary_id);

    /* ---------- V4L2 DMABUF: 先 REQBUFS/QUERYBUF 拿驱动期望的 plane 长度 ---------- */
    struct v4l2_requestbuffers req;
    memset(&req, 0, sizeof(req));
    req.count = NBUF;
    req.type = fmt.type;
    req.memory = V4L2_MEMORY_DMABUF;
    if (ioctl(vfd, VIDIOC_REQBUFS, &req) < 0) { perror("REQBUFS(DMABUF)"); return 1; }
    int n = req.count < NBUF ? req.count : NBUF;
    printf("reqbufs dmabuf: count=%u\n", req.count);

    uint32_t expected_len = 0;
    {
        struct v4l2_buffer qb;
        struct v4l2_plane qp[VIDEO_MAX_PLANES];
        memset(&qb, 0, sizeof(qb)); memset(qp, 0, sizeof(qp));
        qb.type = fmt.type; qb.memory = V4L2_MEMORY_DMABUF; qb.index = 0;
        qb.length = 1; qb.m.planes = qp;
        if (ioctl(vfd, VIDIOC_QUERYBUF, &qb) == 0) expected_len = qp[0].length;
        printf("driver expects plane length=%u\n", expected_len);
    }

    /* ---------- GEM NV12 buffers + dmabuf ---------- */
    struct sbuf bufs[NBUF];
    memset(bufs, 0, sizeof(bufs));
    size_t gem_size = expected_len ? expected_len : (size_t)stride * h * 3 / 2;

    for (int i = 0; i < NBUF; i++) {
        struct rk_gem_create gc;
        memset(&gc, 0, sizeof(gc));
        gc.size = gem_size;
        gc.flags = ROCKCHIP_BO_CONTIG;
        if (ioctl(dfd, DRM_IOCTL_RK_GEM_CREATE, &gc) < 0) {
            perror("RK_GEM_CREATE"); return 1;
        }
        bufs[i].gem = gc.handle;
        if (drmPrimeHandleToFD(dfd, gc.handle, DRM_CLOEXEC, &bufs[i].dmabuf_fd) < 0) {
            perror("PrimeHandleToFD"); return 1;
        }
        uint32_t handles[2] = { gc.handle, gc.handle };
        uint32_t pitches[2] = { stride, stride };
        uint32_t offsets[2] = { 0, stride * h };
        if (drmModeAddFB2(dfd, w, h, DRM_FORMAT_NV12, handles, pitches, offsets,
                          &bufs[i].fb, 0) < 0) {
            perror("AddFB2"); return 1;
        }
    }
    printf("GEM NV12 buffers: %d x %zu bytes, stride=%u uv_off=%u\n",
           NBUF, gem_size, stride, stride * h);

    for (int i = 0; i < n; i++) {
        struct v4l2_buffer b;
        struct v4l2_plane planes[VIDEO_MAX_PLANES];
        memset(&b, 0, sizeof(b)); memset(planes, 0, sizeof(planes));
        b.type = fmt.type; b.memory = V4L2_MEMORY_DMABUF; b.index = i;
        b.length = 1; b.m.planes = planes;
        planes[0].m.fd = bufs[i].dmabuf_fd;
        planes[0].length = gem_size;
        if (ioctl(vfd, VIDIOC_QBUF, &b) < 0) { perror("QBUF(DMABUF)"); return 1; }
    }
    int type = fmt.type;
    if (ioctl(vfd, VIDIOC_STREAMON, &type) < 0) { perror("STREAMON"); return 1; }

    /* ---------- primary black XR24 ---------- */
    uint32_t black_fb = 0;
    if (primary_id) {
        struct drm_mode_create_dumb cd;
        memset(&cd, 0, sizeof(cd));
        cd.width = w; cd.height = h; cd.bpp = 32;
        if (ioctl(dfd, DRM_IOCTL_MODE_CREATE_DUMB, &cd) == 0) {
            struct drm_mode_map_dumb md;
            memset(&md, 0, sizeof(md)); md.handle = cd.handle;
            if (ioctl(dfd, DRM_IOCTL_MODE_MAP_DUMB, &md) == 0) {
                void *m = mmap(0, cd.size, PROT_READ | PROT_WRITE, MAP_SHARED, dfd, md.offset);
                if (m != MAP_FAILED) { memset(m, 0, cd.size); munmap(m, cd.size); }
                drmModeAddFB(dfd, w, h, 24, 32, cd.pitch, cd.handle, &black_fb);
            }
        }
    }

    /* ---------- modeset ---------- */
    int c_crtc = prop_id(dfd, conn->connector_id, DRM_MODE_OBJECT_CONNECTOR, "CRTC_ID");
    int k_mode = prop_id(dfd, crtc_id, DRM_MODE_OBJECT_CRTC, "MODE_ID");
    int k_act  = prop_id(dfd, crtc_id, DRM_MODE_OBJECT_CRTC, "ACTIVE");
    int o_crtc = prop_id(dfd, overlay_id, DRM_MODE_OBJECT_PLANE, "CRTC_ID");
    int o_fb   = prop_id(dfd, overlay_id, DRM_MODE_OBJECT_PLANE, "FB_ID");
    int o_sw   = prop_id(dfd, overlay_id, DRM_MODE_OBJECT_PLANE, "SRC_W");
    int o_sh   = prop_id(dfd, overlay_id, DRM_MODE_OBJECT_PLANE, "SRC_H");
    int o_cw   = prop_id(dfd, overlay_id, DRM_MODE_OBJECT_PLANE, "CRTC_W");
    int o_ch   = prop_id(dfd, overlay_id, DRM_MODE_OBJECT_PLANE, "CRTC_H");

    uint32_t blob = 0;
    if (drmModeCreatePropertyBlob(dfd, &mode, sizeof(mode), &blob) < 0) {
        perror("CreatePropertyBlob"); return 1;
    }
    drmModeAtomicReq *rq = drmModeAtomicAlloc();
    drmModeAtomicAddProperty(rq, conn->connector_id, c_crtc, crtc_id);
    drmModeAtomicAddProperty(rq, crtc_id, k_mode, blob);
    drmModeAtomicAddProperty(rq, crtc_id, k_act, 1);
    drmModeAtomicAddProperty(rq, overlay_id, o_crtc, crtc_id);
    drmModeAtomicAddProperty(rq, overlay_id, o_fb, bufs[0].fb);
    drmModeAtomicAddProperty(rq, overlay_id, o_sw, (uint64_t)w << 16);
    drmModeAtomicAddProperty(rq, overlay_id, o_sh, (uint64_t)h << 16);
    drmModeAtomicAddProperty(rq, overlay_id, o_cw, mode.hdisplay);
    drmModeAtomicAddProperty(rq, overlay_id, o_ch, mode.vdisplay);
    if (black_fb) {
        int p_crtc = prop_id(dfd, primary_id, DRM_MODE_OBJECT_PLANE, "CRTC_ID");
        int p_fb   = prop_id(dfd, primary_id, DRM_MODE_OBJECT_PLANE, "FB_ID");
        int p_sw   = prop_id(dfd, primary_id, DRM_MODE_OBJECT_PLANE, "SRC_W");
        int p_sh   = prop_id(dfd, primary_id, DRM_MODE_OBJECT_PLANE, "SRC_H");
        int p_cw   = prop_id(dfd, primary_id, DRM_MODE_OBJECT_PLANE, "CRTC_W");
        int p_ch   = prop_id(dfd, primary_id, DRM_MODE_OBJECT_PLANE, "CRTC_H");
        drmModeAtomicAddProperty(rq, primary_id, p_crtc, crtc_id);
        drmModeAtomicAddProperty(rq, primary_id, p_fb, black_fb);
        drmModeAtomicAddProperty(rq, primary_id, p_sw, (uint64_t)w << 16);
        drmModeAtomicAddProperty(rq, primary_id, p_sh, (uint64_t)h << 16);
        drmModeAtomicAddProperty(rq, primary_id, p_cw, mode.hdisplay);
        drmModeAtomicAddProperty(rq, primary_id, p_ch, mode.vdisplay);
    }
    if (drmModeAtomicCommit(dfd, rq, DRM_MODE_ATOMIC_ALLOW_MODESET, NULL) < 0) {
        perror("atomic modeset"); return 1;
    }
    drmModeAtomicFree(rq);
    printf("modeset done\n");

    /* ---------- loop ---------- */
    time_t t0 = time(NULL);
    int frames = 0;
    while (!g_stop && time(NULL) - t0 < run_secs) {
        struct pollfd pfd = { .fd = vfd, .events = POLLIN };
        if (poll(&pfd, 1, 1000) <= 0) continue;

        struct v4l2_buffer b;
        struct v4l2_plane planes[VIDEO_MAX_PLANES];
        memset(&b, 0, sizeof(b)); memset(planes, 0, sizeof(planes));
        b.type = fmt.type; b.memory = V4L2_MEMORY_DMABUF;
        b.length = VIDEO_MAX_PLANES; b.m.planes = planes;
        if (ioctl(vfd, VIDIOC_DQBUF, &b) < 0) {
            if (errno == EAGAIN) continue;
            perror("DQBUF"); break;
        }
        int idx = b.index;
        if (idx >= n) { printf("bad index %d\n", idx); break; }

        drmModeAtomicReq *r = drmModeAtomicAlloc();
        drmModeAtomicAddProperty(r, overlay_id, o_fb, bufs[idx].fb);
        if (drmModeAtomicCommit(dfd, r, DRM_MODE_ATOMIC_NONBLOCK, NULL) < 0) {
            /* EAGAIN: 上一帧还没显示完，跳过 */
        }
        drmModeAtomicFree(r);

        planes[0].m.fd = bufs[idx].dmabuf_fd;
        planes[0].length = gem_size;
        if (ioctl(vfd, VIDIOC_QBUF, &b) < 0) { perror("QBUF"); break; }
        frames++;
        if (frames % 60 == 0) {
            printf("frames=%d elapsed=%lds\n", frames, (long)(time(NULL) - t0));
        }
    }

    ioctl(vfd, VIDIOC_STREAMOFF, &fmt.type);
    printf("done frames=%d\n", frames);
    return 0;
}
