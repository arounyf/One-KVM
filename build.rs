fn main() {
    // Compile the HDMI loop-out C engine (rockchip GEM + libdrm) into a static archive.
    compile_loopout();

    // Compile protobuf files for RustDesk protocol
    #[cfg(feature = "rustdesk")]
    compile_protos();

    // Rerun if the script itself changes
    println!("cargo:rerun-if-changed=build.rs");
    println!("cargo:rerun-if-changed=protos/rendezvous.proto");
    println!("cargo:rerun-if-changed=protos/message.proto");
}

/// Compile the HDMI loop-out C engine (rockchip GEM + libdrm) into a static archive.
fn compile_loopout() {
    let target_os = std::env::var("CARGO_CFG_TARGET_OS").unwrap_or_default();
    if target_os != "linux" {
        return;
    }
    let target_arch = std::env::var("CARGO_CFG_TARGET_ARCH").unwrap_or_default();
    let manifest = std::path::PathBuf::from(std::env::var("CARGO_MANIFEST_DIR").unwrap());
    let out = std::path::PathBuf::from(std::env::var("OUT_DIR").unwrap());
    let src = manifest.join("libs/loopout/loopout.c");
    let inc = manifest.join("libs/loopout/vendor/libdrm");
    let libdir = manifest.join("libs/loopout/vendor/lib");
    if !src.exists() {
        println!("cargo:warning=loopout.c missing; loop-out disabled");
        return;
    }
    let cc = match target_arch.as_str() {
        "aarch64" => "aarch64-linux-gnu-gcc",
        "arm" => "arm-linux-gnueabihf-gcc",
        _ => "cc",
    };
    let obj = out.join("loopout.o");
    let ar = out.join("libloopout.a");
    let status = std::process::Command::new(cc)
        .arg("-O2")
        .arg("-fPIC")
        .arg("-I")
        .arg(&inc)
        .arg("-c")
        .arg(&src)
        .arg("-o")
        .arg(&obj)
        .status()
        .expect("failed to run C compiler for loopout");
    assert!(status.success(), "loopout.c compilation failed");
    let _ = std::fs::remove_file(&ar);
    let status = std::process::Command::new("ar")
        .arg("rcs")
        .arg(&ar)
        .arg(&obj)
        .status()
        .expect("failed to run ar for loopout");
    assert!(status.success(), "loopout archive failed");
    println!("cargo:rustc-link-search=native={}", out.display());
    println!("cargo:rustc-link-lib=static=loopout");
    println!("cargo:rustc-link-search=native={}", libdir.display());
    println!("cargo:rustc-link-lib=dylib=drm");
    println!("cargo:rerun-if-changed=libs/loopout/loopout.c");
}

/// Compile protobuf files using protobuf-codegen (same as RustDesk server)
#[cfg(feature = "rustdesk")]
fn compile_protos() {
    let out_dir = std::path::PathBuf::from(std::env::var("OUT_DIR").unwrap());
    let protos_dir = out_dir.join("protos");
    std::fs::create_dir_all(&protos_dir).unwrap();

    protobuf_codegen::Codegen::new()
        .pure()
        .out_dir(&protos_dir)
        .inputs(["protos/rendezvous.proto", "protos/message.proto"])
        .include("protos")
        .customize(protobuf_codegen::Customize::default().tokio_bytes(true))
        .run()
        .expect("Failed to compile protobuf files");

    // Generate mod.rs for the protos module
    let mod_content = r#"pub mod rendezvous;
pub mod message;
"#;
    std::fs::write(protos_dir.join("mod.rs"), mod_content).unwrap();
}
