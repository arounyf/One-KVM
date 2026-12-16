#!/bin/bash
exec docker run --rm -v /root/Repositories/opensource/One-KVM:/project -v /root/.cargo:/root/.cargo -w /project cross-custom-one-kvm:aarch64-unknown-linux-gnu-17a5a bash -lc "cargo build --release --target aarch64-unknown-linux-gnu --features rkmpp"
