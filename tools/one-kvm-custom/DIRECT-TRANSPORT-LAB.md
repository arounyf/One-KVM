# 直连传输实验台（wt-lab）

> 2026-12-03 起。目的：用可复现的测量代替猜测，先确定方案再移植到 one-kvm。

## 为什么

生产代码上反复改参数（pacing/FEC/缓冲）无法区分变量，且用户实测仍卡。
真实有头浏览器 + 动态画面测得：

- 绘制 2fps、帧间隔中位 473ms、最大 1.1s
- `waitKeyframeDrops=39`：等待关键帧时丢弃 P 帧
- NACK 119，ABR 从 4000 降到 1013kbps

需要隔离：pacing、FEC、关键帧通道、抖动缓冲、网络损伤各自的影响。

## 工具

| 用途 | 工具 |
|---|---|
| 浏览器 | Playwright + 系统 Chrome/Edge，**有头**，GPU |
| QUIC 观测 | wtransport/quinn qlog；Chrome NetLog |
| 网络损伤 | 6.12 `tc netem`（按 UDP 端口精确作用） |
| 抓包 | tcpdump/tshark |
| 吞吐基线 | iperf3 |

## 实验台

独立目录 `/root/Repositories/local/kvm-products/build-host/wt-lab`（6.12），不依赖 one-kvm：

- Rust + wtransport，UDP 4443
- 预编码 H.264 动态测试序列（ffmpeg testsrc2，60fps，带时间戳），
  Python 预处理成 `frames.bin`（每帧 len/key/pts）
- 浏览器页面：WebCodecs 解码 + canvas，实时上报指标到服务端
- 服务端可选：
  - `PACE=0|kbps`
  - `FEC=0|4`
  - `KEY=datagram|stream|both`
  - `DELAY=0|50|100`（客户端）
- 指标：
  - PTS→绘制延迟（最近 2s 最小值基准）
  - 帧间隔 P50/P95/max、>40ms 次数
  - 丢帧、NACK、FEC 恢复
  - 实际包量/比特率

## 矩阵

| # | 丢包 | 延迟 | pacing | FEC | keyframe | 客户端缓冲 |
|---|---|---|---|---|---|---|
| 1 | 0 | 0 | off | off | datagram | 0 |
| 2 | 0 | 0 | on | off | datagram | 0 |
| 3 | 0 | 0 | off | off | stream | 0 |
| 4 | 0 | 0 | off | xor4 | datagram | 0 |
| 5 | 1/5/10% | 0 | 最优组合 | | | 0 |
| 6 | 5/10% | 50ms | 最优组合 | | | 0/50/100 |

每项跑 20s，收集指标，输出 CSV。

## 移植标准

- 好网络：P95 帧间隔 ≤ 20ms，延迟（相对基线）≤ 40ms，0 丢帧
- 5% 丢包：≥ 55fps，P95 间隔 ≤ 30ms
- 10% 丢包：≥ 45fps，无 >200ms 卡顿
- 20% 丢包：不冻屏，允许降画质

## 当前生产代码状态

- 6.68 上最后一版：`0.2.9+custom12030445`（关闭 pacing、按需 FEC）
- 源码：test-612:/root/Repositories/opensource/One-KVM，分支 custom/v261101
- 提交：`17a2dba`（已推 Gitee 备份分支）

## 首批实验结果（2026-12-03，720p60 / 2.5Mbps 动态序列 / 有头 Chromium）

| 配置 | fps | 间隔 P95 | 延迟 P50 | 等待关键帧丢帧 | NACK |
|---|---|---|---|---|---|
| 基线（无 pacing/FEC，关键帧 datagram） | 59.4 | 16.8ms | 10.1ms | 0 | 0 |
| 关键帧走可靠流 | 57.9 | 16.9ms | 12.4ms | 0 | 0 |
| pacing=4000（高于源码率） | 57.2 | 16.9ms | 9.8ms | 0 | 0 |
| **pacing=1500（低于源码率）** | **2.3** | **1401ms** | **387ms** | **532** | 76 |
| FEC 常开、5% 丢包 | 58.5 | 16.8ms | 48.8ms | 0 | 2208 |
| 5% 丢包、无 FEC | 53.5 | 33.4ms | 9.3ms | 2 | 16 |

结论：

1. **关键帧走可靠流不是卡顿主因**（无丢包下与 datagram 基本相同）
2. **pacing 低于实际发送速率 = 灾难**：队列持续积压，fps 崩到 2.3、延迟 1.4 秒
3. FEC 能提升丢包下帧率，但 NACK 不等校验片会制造重传风暴；需要延迟 NACK

## 已移植到生产的修复

- 关闭 pacing（`patch-direct-nopace.py`）：pacer 始终直接排空
- FEC 仍按需：收到 NACK 后 5 秒内启用
- 有校验片的帧等 60ms 再 NACK
- 生产实测（有头 Chromium + 鼠标动态 + 确认 `transport=webtransport`）：
  - 好网络：61.3fps，延迟 P50 3ms / P95 6ms，间隔 P95 18.5ms，0 丢帧
  - 10% UDP 丢包：56.5fps，延迟 P50 2ms / P95 5ms，间隔 P95 32.5ms，NACK 54

## 待继续

- 10% 以上丢包下 FEC/NACK 策略（校验片长度、乱序解码、RS 4+2）
- qlog 分析拥塞窗口与丢包分布
