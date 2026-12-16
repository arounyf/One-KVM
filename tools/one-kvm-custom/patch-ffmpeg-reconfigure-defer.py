"""配置切换后无画面：FFmpeg HW 编码器未初始化时 reconfigure 直接报错并卡死。

现象（6.68 / RK3566）：
- 切换视频格式/码率后，WebTransport 会话反复建立又断开
- 日志：FFmpeg HW reconfigure failed: Encoder not initialized for reconfigure
- 随后持续：FFmpeg HW encode failed: avcodec_send_packet failed (ret=-11)
- 只有重启 one-kvm 才能恢复

原因：新会话开始时 ABR 下发 SetBitrateRaw，但 FFmpeg HW 编码器要等第一帧解码后
才懒初始化；此时 reconfigure 返回错误，错误向上传播后管线进入坏状态。

修复：reconfigure 遇到“Encoder not initialized for reconfigure”时只记日志并忽略，
让编码器按首次初始化时的码率起来；后续 ABR 会再调整。
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"

p = os.path.join(ROOT, "src/video/pipeline/shared.rs")
s = open(p, encoding="utf-8").read()

if "deferring reconfigure" in s:
    print("[SKIP] shared.rs（已打过）")
    sys.exit(0)

old = """            if let Some(ref mut pipeline) = state.ffmpeg_hw_pipeline {
                pipeline
                    .reconfigure(bitrate_kbps as i32, gop_size as i32)
                    .map_err(|e| {
                        let detail = if e.is_empty() {
                            ffmpeg_hw_last_error()
                        } else {
                            e
                        };
                        AppError::VideoError(format!("FFmpeg HW reconfigure failed: {}", detail))
                    })?;
                return Ok(());
            }"""
new = """            if let Some(ref mut pipeline) = state.ffmpeg_hw_pipeline {
                match pipeline.reconfigure(bitrate_kbps as i32, gop_size as i32) {
                    Ok(()) => return Ok(()),
                    Err(e) => {
                        let detail = if e.is_empty() {
                            ffmpeg_hw_last_error()
                        } else {
                            e
                        };
                        // 编码器是懒初始化的：新会话的 ABR 命令可能早于第一帧。
                        // 此时不能把错误往上抛，否则管线会卡在 EAGAIN。
                        if detail.contains("Encoder not initialized for reconfigure") {
                            warn!(
                                "FFmpeg HW not ready, deferring reconfigure to first frame: {}",
                                detail
                            );
                            return Ok(());
                        }
                        return Err(AppError::VideoError(format!(
                            "FFmpeg HW reconfigure failed: {}",
                            detail
                        )));
                    }
                }
            }"""
if s.count(old) != 1:
    sys.exit(f"[FAIL] 匹配 {s.count(old)} 次")
open(p, "w", encoding="utf-8", newline="\n").write(s.replace(old, new, 1))
print("[OK] FFmpeg HW reconfigure 未初始化时延迟")
