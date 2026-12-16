# One-KVM 自定义升级通道

- 通道根地址：`https://dl.runyf.cn/one-kvm`
- 清单：`v1/channels.json`、`v1/releases.json`
- 二进制：`v1/bin/<version>/one-kvm-<target-triple>`
- 存储目录：`/root/zfile/ssd/one-kvm/v1`
- 版本规则：3 段数字，例如 `0.2.10`
- 客户端不需要任何更新相关环境变量

## 发布

```bash
python3 /root/one-kvm-channel/publish.py \
  --version 0.2.10 --channel beta \
  --dir /root/one-kvm-channel/bin-0.2.10 \
  --notes-file notes.txt
```

稳定版把 `--channel` 改成 `stable`。

`--dir` 里的文件按三元组命名：

```text
one-kvm-aarch64-unknown-linux-gnu
```

## 通道

`channels.json` 是两个指针：

```json
{
  "stable": "0.2.10",
  "beta": "0.2.10"
}
```

- 发布 beta 只改 `beta` 指针
- 验收通过后再发布 stable，或直接改 `stable` 指针
- head 必须指向 `releases.json` 里 artifacts 完整的版本

## 源码

升级地址和版本号固化在源码：

- `Cargo.toml` 的 `version`
- `src/update/mod.rs` 的 `DEFAULT_UPDATE_BASE_URL`
- `current_version_for_update()` 只读 `CARGO_PKG_VERSION`

补丁脚本：`tools/one-kvm-custom/patch-update-channel.py`

## 废弃

`4part-version.patch` 已废弃，不再使用 4 段版本。
