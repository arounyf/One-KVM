"""直连弱网阶段 2.4：关键帧双通道 + 即时抖动缓冲。

20% 丢包实测：NACK/丢帧计数为 0（帧都到了），但丢包末段仍有 2 秒冻屏。
- 关键帧只走可靠流：20% 丢包时 QUIC 重传慢，IDR 迟迟到不齐，客户端只能等
- 抖动缓冲只在统计层面缓慢上调，丢包开始的那几秒来不及

改法：
- 服务端：丢包状态（收到 NACK 或关键帧请求后 5 秒）关键帧同时走
  可靠流 + datagram（分片双份，并保留给 NACK）
- 客户端：按 PTS 去重（lastDecodedPts），避免同一 IDR 解两次
- 客户端：每帧解码时按实际晚到量立即 `bumpPlaybackDelay`（上限 150ms）

用法：
    python3 tools/one-kvm-custom/patch-direct-netfix.py [仓库根目录]
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/one-kvm"


def patch(rel, pairs, marker):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding="utf-8").read()
    if marker in s:
        print(f"[SKIP] {rel}（已打过）")
        return
    for old, new in pairs:
        n = s.count(old)
        if n != 1:
            sys.exit(f"[FAIL] {rel}: 匹配 {n} 次（需要 1 次） -> {old[:80]!r}")
        s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] {rel}")


# ---- 服务端：关键帧请求进入丢包状态；丢包时关键帧双通道 ----
patch("src/web/wt_video.rs", [
    (
        """                                    "keyframe" | "k" => {
                                        let _ =
                                            state.stream_manager.request_keyframe().await;
                                    }""",
        """                                    "keyframe" | "k" => {
                                        lossy_until =
                                            Some(Instant::now() + Duration::from_secs(5));
                                        let _ =
                                            state.stream_manager.request_keyframe().await;
                                    }""",
    ),
    (
        """                if key {
                    // IDR 走 QUIC 可靠流：丢包由 QUIC 自动重传，避免 datagram 缺片
                    if let Ok(opening) = connection.open_uni().await {""",
        """                if key {
                    // 丢包期间：IDR 同时走 datagram（双份）和可靠流，谁先齐先解
                    let lossy = lossy_until
                        .map(|until| until > Instant::now())
                        .unwrap_or(false);
                    if lossy {
                        let _ =
                            send_video_fragments(&connection, seq, true, pts_us, data, true);
                        retained.push_back((seq, pts_us, frame.clone()));
                        while retained.len() > MAX_RETAINED_FRAMES {
                            retained.pop_front();
                        }
                    }
                    // 同时走 QUIC 可靠流：丢包由 QUIC 自动重传，避免 datagram 缺片
                    if let Ok(opening) = connection.open_uni().await {""",
    ),
], marker="谁先齐先解")

# ---- 客户端：PTS 去重 + 即时延迟上调 ----
patch("web/src/lib/mediaClock.ts", [
    (
        """export function playbackDelayMs(): number {
  return dynamicDelayMs
}""",
        """export function playbackDelayMs(): number {
  return dynamicDelayMs
}

/** 帧实际晚到时立即上调缓冲（只升不降，降由 updateDelay 慢慢做）。 */
export function bumpPlaybackDelay(targetMs: number) {
  const target = Math.max(DIRECT_AV_DELAY_MS, Math.min(MAX_DYNAMIC_DELAY_MS, targetMs))
  if (target > dynamicDelayMs) dynamicDelayMs = target
}""",
    ),
], marker="bumpPlaybackDelay")

patch("web/src/composables/useH264Direct.ts", [
    (
        "import { estimateOffsetMs, noteTimestamp, playbackDelayMs, resetMediaClock } from '@/lib/mediaClock'",
        "import { bumpPlaybackDelay, estimateOffsetMs, noteTimestamp, playbackDelayMs, resetMediaClock } from '@/lib/mediaClock'",
    ),
    (
        """  let nackTimer: number | null = null
  let lastAudioSeq = -1""",
        """  let nackTimer: number | null = null
  let lastAudioSeq = -1
  let lastDecodedPts = -1""",
    ),
    (
        """  function handleFrame(key: boolean, pts: number, data: Uint8Array) {
    noteTimestamp(pts / 1000)
    if (!decoder) {""",
        """  function handleFrame(key: boolean, pts: number, data: Uint8Array) {
    noteTimestamp(pts / 1000)
    // 同一帧可能同时从可靠流和 datagram 到达：按 PTS 去重；
    // 但解码链已断（needKeyframe）时允许迟到的关键帧
    if (!key && pts <= lastDecodedPts) return
    if (key && pts <= lastDecodedPts && !needKeyframe) return
    if (!decoder) {""",
    ),
    (
        """      bytesWindow += data.byteLength
      framesWindow += 1""",
        """      lastDecodedPts = pts
      bytesWindow += data.byteLength
      framesWindow += 1""",
    ),
    (
        """  function drawFrame(frame: VideoFrame) {
    const ptsMs = frame.timestamp / 1000
    noteTimestamp(ptsMs)""",
        """  function drawFrame(frame: VideoFrame) {
    const ptsMs = frame.timestamp / 1000
    noteTimestamp(ptsMs)
    const offset = estimateOffsetMs()
    if (offset !== null) {
      const late = performance.now() - (ptsMs + offset)
      if (late > 15) bumpPlaybackDelay(late + 40)
    }""",
    ),
    (
        """    lastAudioSeq = -1
    maxBitrateKbps = 0""",
        """    lastAudioSeq = -1
    lastDecodedPts = -1
    maxBitrateKbps = 0""",
    ),
], marker="lastDecodedPts")

print("关键帧双通道 + 即时抖动缓冲（阶段 2.4）补丁完成")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
