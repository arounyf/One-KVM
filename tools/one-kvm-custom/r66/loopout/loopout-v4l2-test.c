// loopout-v4l2-test.c — 在板子上独立验证环出引擎（不依赖 one-kvm）
//
// 从 /dev/video0 采集（默认请求 1920x1080 BGR24），把每帧交给 loopout 引擎，
// 引擎把它显示到 HDMI OUT。用于 RK3588 上验证 VOP2 + HDMI TX 链路。
// 同时支持单平面与多平面（rk_hdmirx / rkcif 都是 mplane）。
//
// 编译（x86 构建机上交叉编译）：
//   aarch64-linux-gnu-gcc -O2 -o loopout-v4l2-test loopout-v4l2-test.c \
//       libloopout.a -I vendor/libdrm -L vendor/lib -ldrm
// 运行（板上，先停 one-kvm）：
//   ./loopout-v4l2-test [-t 秒] [-s 1920x1080] [--native] [--nv12]

#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <linux/videodev2.h>

extern int loopout_init(int w, int h, int stride, int size, unsigned int fourcc);
extern int loopout_submit(const void *frame);
extern void loopout_close(void);

#define NBUF 4
/* AIoT-3588A 实测口径：BGR24 的内存是 R,G,B，主平面要声明 RGB888 */
#define DRM_FORMAT_RGB888 0x34324752u
#define DRM_FORMAT_NV12   0x3231564eu

static void fourcc_str(uint32_t f, char out[5])
{
    out[0] = f & 0xff; out[1] = (f >> 8) & 0xff;
    out[2] = (f >> 16) & 0xff; out[3] = (f >> 24) & 0xff; out[4] = 0;
}

int main(int argc, char **argv)
{
    const char *dev = "/dev/video0";
    int seconds = 15, native = 0, init_only = 0;
    int want_w = 1920, want_h = 1080;
    uint32_t want_fmt = V4L2_PIX_FMT_BGR24;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "-t") && i + 1 < argc) seconds = atoi(argv[++i]);
        else if (!strcmp(argv[i], "-d") && i + 1 < argc) dev = argv[++i];
        else if (!strcmp(argv[i], "--nv12")) want_fmt = V4L2_PIX_FMT_NV12;
        else if (!strcmp(argv[i], "--native")) native = 1;
        else if (!strcmp(argv[i], "--init-only")) init_only = 1;
        else if (!strcmp(argv[i], "-s") && i + 1 < argc) sscanf(argv[++i], "%dx%d", &want_w, &want_h);
    }

    int fd = open(dev, O_RDWR | O_NONBLOCK);
    if (fd < 0) { perror("open"); return 1; }

    struct v4l2_capability cap;
    memset(&cap, 0, sizeof(cap));
    if (ioctl(fd, VIDIOC_QUERYCAP, &cap) < 0) { perror("QUERYCAP"); return 1; }
    int mplane = !(cap.device_caps & V4L2_CAP_VIDEO_CAPTURE) &&
                 (cap.device_caps & V4L2_CAP_VIDEO_CAPTURE_MPLANE);
    printf("driver=%s card=%s caps=0x%08x %s\n", cap.driver, cap.card, cap.device_caps,
           mplane ? "MPLANE" : "SINGLE");

    uint32_t type = mplane ? V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE
                           : V4L2_BUF_TYPE_VIDEO_CAPTURE;

    struct v4l2_format f;
    memset(&f, 0, sizeof(f));
    f.type = type;
    if (ioctl(fd, VIDIOC_G_FMT, &f) < 0) { perror("G_FMT"); return 1; }
    uint32_t w, h, bpl, fourcc, sizeimg = 0;
    if (mplane) {
        char fs[5]; fourcc_str(f.fmt.pix_mp.pixelformat, fs);
        printf("current: %ux%u %s bpl=%u size=%u planes=%u\n",
               f.fmt.pix_mp.width, f.fmt.pix_mp.height, fs,
               f.fmt.pix_mp.plane_fmt[0].bytesperline,
               f.fmt.pix_mp.plane_fmt[0].sizeimage, f.fmt.pix_mp.num_planes);
        if (!native) {
            f.fmt.pix_mp.width = want_w;
            f.fmt.pix_mp.height = want_h;
            f.fmt.pix_mp.pixelformat = want_fmt;
            f.fmt.pix_mp.field = V4L2_FIELD_NONE;
            if (ioctl(fd, VIDIOC_S_FMT, &f) < 0) perror("S_FMT");
        }
        w = f.fmt.pix_mp.width; h = f.fmt.pix_mp.height;
        bpl = f.fmt.pix_mp.plane_fmt[0].bytesperline;
        sizeimg = f.fmt.pix_mp.plane_fmt[0].sizeimage;
        fourcc = (f.fmt.pix_mp.pixelformat == V4L2_PIX_FMT_NV12) ? DRM_FORMAT_NV12
                                                                 : DRM_FORMAT_RGB888;
    } else {
        char fs[5]; fourcc_str(f.fmt.pix.pixelformat, fs);
        printf("current: %ux%u %s bpl=%u size=%u\n", f.fmt.pix.width, f.fmt.pix.height,
               fs, f.fmt.pix.bytesperline, f.fmt.pix.sizeimage);
        if (!native) {
            f.fmt.pix.width = want_w;
            f.fmt.pix.height = want_h;
            f.fmt.pix.pixelformat = want_fmt;
            f.fmt.pix.field = V4L2_FIELD_NONE;
            if (ioctl(fd, VIDIOC_S_FMT, &f) < 0) perror("S_FMT");
        }
        w = f.fmt.pix.width; h = f.fmt.pix.height;
        bpl = f.fmt.pix.bytesperline;
        sizeimg = f.fmt.pix.sizeimage;
        fourcc = (f.fmt.pix.pixelformat == V4L2_PIX_FMT_NV12) ? DRM_FORMAT_NV12
                                                              : DRM_FORMAT_RGB888;
    }
    printf("using  : %ux%u bpl=%u size=%u fourcc=0x%08x\n", w, h, bpl, sizeimg, fourcc);

    if (init_only) {
        /* 只做 DRM modeset，不碰 V4L2 队列：验证平面/模式是否安全 */
        if (loopout_init((int)w, (int)h, (int)bpl, (int)sizeimg, fourcc) < 0) {
            fprintf(stderr, "loopout_init failed\n");
            return 2;
        }
        printf("loopout_init ok, holding %ds\n", seconds);
        sleep(seconds);
        loopout_close();
        close(fd);
        return 0;
    }

    struct v4l2_requestbuffers rb;
    memset(&rb, 0, sizeof(rb));
    rb.count = NBUF; rb.type = type; rb.memory = V4L2_MEMORY_MMAP;
    if (ioctl(fd, VIDIOC_REQBUFS, &rb) < 0) { perror("REQBUFS"); return 1; }
    printf("buffers: %u\n", rb.count);

    void *map[NBUF]; size_t len[NBUF];
    for (uint32_t i = 0; i < rb.count; i++) {
        struct v4l2_buffer b; memset(&b, 0, sizeof(b));
        struct v4l2_plane planes[VIDEO_MAX_PLANES]; memset(planes, 0, sizeof(planes));
        b.type = type; b.memory = V4L2_MEMORY_MMAP; b.index = i;
        b.m.planes = mplane ? planes : NULL;
        b.length = mplane ? VIDEO_MAX_PLANES : 0;
        if (ioctl(fd, VIDIOC_QUERYBUF, &b) < 0) { perror("QUERYBUF"); return 1; }
        len[i] = mplane ? planes[0].length : b.length;
        off_t off = mplane ? planes[0].m.mem_offset : b.m.offset;
        map[i] = mmap(0, len[i], PROT_READ | PROT_WRITE, MAP_SHARED, fd, off);
        if (map[i] == MAP_FAILED) { perror("mmap"); return 1; }
        if (ioctl(fd, VIDIOC_QBUF, &b) < 0) { perror("QBUF"); return 1; }
    }

    uint32_t size = 0;
    for (uint32_t i = 0; i < rb.count; i++) if (len[i] > size) size = len[i];
    printf("buffer length: %u\n", size);

    if (loopout_init((int)w, (int)h, (int)bpl, (int)size, fourcc) < 0) {
        fprintf(stderr, "loopout_init failed (fmt fourcc=0x%08x)\n", fourcc);
        return 2;
    }
    printf("loopout_init ok\n");

    if (ioctl(fd, VIDIOC_STREAMON, &type) < 0) { perror("STREAMON"); return 1; }

    int frames = 0, submitted = 0;
    time_t start = time(NULL);
    while (time(NULL) - start < seconds) {
        struct pollfd pfd = { .fd = fd, .events = POLLIN };
        if (poll(&pfd, 1, 300) <= 0) continue;
        struct v4l2_buffer b; memset(&b, 0, sizeof(b));
        struct v4l2_plane planes[VIDEO_MAX_PLANES]; memset(planes, 0, sizeof(planes));
        b.type = type; b.memory = V4L2_MEMORY_MMAP;
        b.m.planes = mplane ? planes : NULL;
        b.length = mplane ? VIDEO_MAX_PLANES : 0;
        if (ioctl(fd, VIDIOC_DQBUF, &b) < 0) {
            if (errno == EAGAIN) continue;
            perror("DQBUF"); break;
        }
        frames++;
        uint32_t used = mplane ? planes[0].bytesused : b.bytesused;
        if (used > 0) {
            void *p = (uint8_t *)map[b.index];
            if (loopout_submit(p) == 0) submitted++;
        }
        ioctl(fd, VIDIOC_QBUF, &b);
    }

    ioctl(fd, VIDIOC_STREAMOFF, &type);
    printf("frames=%d submitted=%d in %ds\n", frames, submitted, seconds);
    loopout_close();
    close(fd);
    return 0;
}
