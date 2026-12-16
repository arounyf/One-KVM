"""RKMPP DMA 按码率档位预设 QP/RC 模式（代码内，不暴露 UI）。

档位由实际 kbps 推导：
  0..1500      Speed    CBR, QP 30 / 20 / 38
  1501..6000   Balanced CBR, QP 23 / 18 / 30
  >6000        Quality  VBR, QP 18 / 14 / 24
B 帧/lookahead 保持关闭（KVM 实时）。
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"


def patch(rel, pairs, marker):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding="utf-8").read()
    if marker in s:
        print(f"[SKIP] {rel}")
        return
    for old, new in pairs:
        n = s.count(old)
        if n != 1:
            sys.exit(f"[FAIL] {rel}: 匹配 {n} 次 -> {old[:90]!r}")
        s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] {rel}")


patch("src/config/schema/common.rs", [
    (
        "    pub fn from_kbps(kbps: u32) -> Self {",
        """    /// 按实际码率归类到 Speed/Balanced/Quality（用于编码器 QP/RC 预设）。
    pub fn quality_tier(kbps: u32) -> Self {
        match kbps {
            0..=1500 => Self::Speed,
            1501..=6000 => Self::Balanced,
            _ => Self::Quality,
        }
    }

    /// (qp_init, qp_min, qp_max)
    pub fn qp_profile(&self) -> (i32, i32, i32) {
        match self {
            Self::Speed => (30, 20, 38),
            Self::Balanced => (23, 18, 30),
            Self::Quality => (18, 14, 24),
            Self::Custom(_) => (23, 18, 30),
        }
    }

    /// 1 = VBR, 0 = CBR
    pub fn rc_mode_code(&self) -> i32 {
        match self {
            Self::Quality => 1,
            _ => 0,
        }
    }

    pub fn from_kbps(kbps: u32) -> Self {""",
    ),
], marker="qp_profile")

patch("libs/hwcodec/cpp/ffmpeg_hw/rkmpp_dmabuf_ffi.h", [
    (
        "RkmppDmaEncoder *rkmpp_dma_new(int width, int height, int stride, int format,\n                              int codec, int fps, int kbps, int gop,\n                              const int *fds, const size_t *sizes, size_t count);",
        "RkmppDmaEncoder *rkmpp_dma_new(int width, int height, int stride, int format,\n                              int codec, int fps, int kbps, int gop,\n                              int rc_mode, int qp_init, int qp_min, int qp_max,\n                              const int *fds, const size_t *sizes, size_t count);",
    ),
    (
        "int rkmpp_dma_reconfigure(RkmppDmaEncoder *encoder, int kbps, int gop);",
        "int rkmpp_dma_reconfigure(RkmppDmaEncoder *encoder, int kbps, int gop,\n                          int rc_mode, int qp_init, int qp_min, int qp_max);",
    ),
], marker="int rc_mode, int qp_init")

patch("libs/hwcodec/cpp/ffmpeg_hw/rkmpp_dmabuf.cpp", [
    (
        "    int decoded_stride = 0, decoded_vstride = 0;",
        "    int decoded_stride = 0, decoded_vstride = 0;\n"
        "    int rc_mode = 0, qp_init = 23, qp_min = 18, qp_max = 30;",
    ),
    (
        "extern \"C\" int rkmpp_dma_reconfigure(RkmppDmaEncoder *e, int kbps, int gop) {",
        "extern \"C\" int rkmpp_dma_reconfigure(RkmppDmaEncoder *e, int kbps, int gop,\n"
        "                                      int rc_mode, int qp_init, int qp_min, int qp_max) {",
    ),
    (
        "    const int bps = kbps * 1000;\n    if (!set_cfg(e, \"rc:bps_target\", bps) ||",
        "    const int bps = kbps * 1000;\n"
        "    e->rc_mode = rc_mode;\n    e->qp_init = qp_init;\n    e->qp_min = qp_min;\n    e->qp_max = qp_max;\n"
        "    const int mpp_rc = rc_mode ? MPP_ENC_RC_MODE_VBR : MPP_ENC_RC_MODE_CBR;\n"
        "    if (!set_cfg(e, \"rc:mode\", mpp_rc) ||\n"
        "        !set_cfg(e, \"rc:qp_init\", qp_init) ||\n"
        "        !set_cfg(e, \"rc:qp_min\", qp_min) ||\n"
        "        !set_cfg(e, \"rc:qp_max\", qp_max) ||\n"
        "        !set_cfg(e, \"rc:qp_min_i\", qp_min) ||\n"
        "        !set_cfg(e, \"rc:qp_max_i\", qp_max) ||\n"
        "        !set_cfg(e, \"rc:bps_target\", bps) ||",
    ),
    (
        "extern \"C\" RkmppDmaEncoder *rkmpp_dma_new(\n    int width, int height, int stride, int format, int codec, int fps,\n    int kbps, int gop, const int *fds, const size_t *sizes, size_t count) {",
        "extern \"C\" RkmppDmaEncoder *rkmpp_dma_new(\n    int width, int height, int stride, int format, int codec, int fps,\n    int kbps, int gop, int rc_mode, int qp_init, int qp_min, int qp_max,\n    const int *fds, const size_t *sizes, size_t count) {",
    ),
    (
        "    if (rkmpp_dma_reconfigure(e, kbps, gop)) { delete e; return nullptr; }",
        "    if (rkmpp_dma_reconfigure(e, kbps, gop, rc_mode, qp_init, qp_min, qp_max)) { delete e; return nullptr; }",
    ),
    (
        "extern \"C\" RkmppDmaEncoder *rkmpp_dma_new(int,int,int,int,int,int,int,int,const int*,const size_t*,size_t) {",
        "extern \"C\" RkmppDmaEncoder *rkmpp_dma_new(int,int,int,int,int,int,int,int,int,int,int,int,const int*,const size_t*,size_t) {",
    ),
    (
        "extern \"C\" int rkmpp_dma_reconfigure(RkmppDmaEncoder*,int,int) { return -1; }",
        "extern \"C\" int rkmpp_dma_reconfigure(RkmppDmaEncoder*,int,int,int,int,int,int) { return -1; }",
    ),
], marker="rc:qp_init")

patch("libs/hwcodec/src/rkmpp_dmabuf.rs", [
    (
        "    pub bitrate_kbps: u32,\n    pub gop: u32,\n}",
        "    pub bitrate_kbps: u32,\n    pub gop: u32,\n    pub rc_mode: i32,\n    pub qp_init: i32,\n    pub qp_min: i32,\n    pub qp_max: i32,\n}",
    ),
    (
        "    fn rkmpp_dma_new(\n        width: c_int,\n        height: c_int,\n        stride: c_int,\n        format: c_int,\n        codec: c_int,\n        fps: c_int,\n        kbps: c_int,\n        gop: c_int,\n        fds: *const c_int,",
        "    fn rkmpp_dma_new(\n        width: c_int,\n        height: c_int,\n        stride: c_int,\n        format: c_int,\n        codec: c_int,\n        fps: c_int,\n        kbps: c_int,\n        gop: c_int,\n        rc_mode: c_int,\n        qp_init: c_int,\n        qp_min: c_int,\n        qp_max: c_int,\n        fds: *const c_int,",
    ),
    (
        "                config.bitrate_kbps as _,\n                config.gop as _,\n                fds.as_ptr(),",
        "                config.bitrate_kbps as _,\n                config.gop as _,\n                config.rc_mode as _,\n                config.qp_init as _,\n                config.qp_min as _,\n                config.qp_max as _,\n                fds.as_ptr(),",
    ),
    (
        "    fn rkmpp_dma_reconfigure(encoder: *mut c_void, kbps: c_int, gop: c_int) -> c_int;",
        "    fn rkmpp_dma_reconfigure(\n        encoder: *mut c_void,\n        kbps: c_int,\n        gop: c_int,\n        rc_mode: c_int,\n        qp_init: c_int,\n        qp_min: c_int,\n        qp_max: c_int,\n    ) -> c_int;",
    ),
    (
        "    pub fn reconfigure(&mut self, kbps: u32, gop: u32) -> Result<(), String> {\n        if kbps > c_int::MAX as u32 || gop > c_int::MAX as u32 {\n            return Err(\"DMA encoder parameter overflow\".into());\n        }\n        if unsafe { rkmpp_dma_reconfigure(self.ctx.as_ptr(), kbps as _, gop as _) } != 0 {\n            return Err(last_error());\n        }\n        Ok(())\n    }",
        "    pub fn reconfigure(\n        &mut self,\n        kbps: u32,\n        gop: u32,\n        rc_mode: i32,\n        qp_init: i32,\n        qp_min: i32,\n        qp_max: i32,\n    ) -> Result<(), String> {\n        if kbps > c_int::MAX as u32 || gop > c_int::MAX as u32 {\n            return Err(\"DMA encoder parameter overflow\".into());\n        }\n        if unsafe {\n            rkmpp_dma_reconfigure(\n                self.ctx.as_ptr(),\n                kbps as _,\n                gop as _,\n                rc_mode as _,\n                qp_init as _,\n                qp_min as _,\n                qp_max as _,\n            )\n        } != 0\n        {\n            return Err(last_error());\n        }\n        Ok(())\n    }",
    ),
], marker="qp_init")

patch("src/video/pipeline/dmabuf.rs", [
    (
        "            bitrate_kbps: config.bitrate_kbps(),\n            gop: config.gop_size().max(1),",
        "            bitrate_kbps: config.bitrate_kbps(),\n            gop: config.gop_size().max(1),\n            rc_mode: BitratePreset::quality_tier(config.bitrate_kbps()).rc_mode_code(),\n            qp_init: BitratePreset::quality_tier(config.bitrate_kbps()).qp_profile().0,\n            qp_min: BitratePreset::quality_tier(config.bitrate_kbps()).qp_profile().1,\n            qp_max: BitratePreset::quality_tier(config.bitrate_kbps()).qp_profile().2,",
    ),
    (
        "                        if let Err(error) = encoder.reconfigure(bitrate_kbps, config.gop_size().max(1))\n                        {",
        "                        let tier = BitratePreset::quality_tier(bitrate_kbps);\n                        let (qp_init, qp_min, qp_max) = tier.qp_profile();\n                        if let Err(error) = encoder.reconfigure(\n                            bitrate_kbps,\n                            config.gop_size().max(1),\n                            tier.rc_mode_code(),\n                            qp_init,\n                            qp_min,\n                            qp_max,\n                        ) {",
    ),
], marker="quality_tier")

print("RKMPP DMA QP/RC 预设补丁完成")
