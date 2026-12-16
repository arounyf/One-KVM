"""版本号支持 x.y.z 与 x.y.z-beta，stable 优先于同核心的 beta。"""
import os
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM"
path = os.path.join(ROOT, "src/update/mod.rs")
text = open(path, encoding="utf-8").read()

OLD_PARSE = '''fn parse_version(input: &str) -> Result<String> {
    parse_version_parts(input)?;
    Ok(input.to_string())
}

fn compare_versions(a: &str, b: &str) -> Result<std::cmp::Ordering> {
    let pa = parse_version_parts(a)?;
    let pb = parse_version_parts(b)?;
    Ok(compare_version_parts(&pa, &pb))
}

fn parse_version_parts(input: &str) -> Result<[u64; 3]> {
    let parts: Vec<&str> = input.split('.').collect();
    if parts.len() != 3 {
        return Err(AppError::Internal(format!(
            "Invalid version {}, expected x.x.x",
            input
        )));
    }
    let mut out = [0u64; 3];
    for (i, p) in parts.iter().enumerate() {
        if p.is_empty() || !p.chars().all(|c| c.is_ascii_digit()) {
            return Err(AppError::Internal(format!(
                "Invalid version {}, expected numeric x.x.x",
                input
            )));
        }
        out[i] = p
            .parse::<u64>()
            .map_err(|e| AppError::Internal(format!("Invalid version component {}: {}", p, e)))?;
    }
    Ok(out)
}'''

NEW_PARSE = '''#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct VersionParts {
    core: [u64; 3],
    is_beta: bool,
}

fn parse_version(input: &str) -> Result<String> {
    parse_version_parts(input)?;
    Ok(input.to_string())
}

fn compare_versions(a: &str, b: &str) -> Result<std::cmp::Ordering> {
    let pa = parse_version_parts(a)?;
    let pb = parse_version_parts(b)?;
    Ok(compare_version_parts(&pa, &pb))
}

fn parse_version_parts(input: &str) -> Result<VersionParts> {
    let (core, suffix) = match input.split_once('-') {
        Some((core, suffix)) => (core, Some(suffix)),
        None => (input, None),
    };
    let is_beta = match suffix {
        None => false,
        Some("beta") => true,
        Some(_) => {
            return Err(AppError::Internal(format!(
                "Invalid version {}, expected x.x.x or x.x.x-beta",
                input
            )));
        }
    };
    let parts: Vec<&str> = core.split('.').collect();
    if parts.len() != 3 {
        return Err(AppError::Internal(format!(
            "Invalid version {}, expected x.x.x or x.x.x-beta",
            input
        )));
    }
    let mut out = [0u64; 3];
    for (i, p) in parts.iter().enumerate() {
        if p.is_empty() || !p.chars().all(|c| c.is_ascii_digit()) {
            return Err(AppError::Internal(format!(
                "Invalid version {}, expected numeric x.x.x or x.x.x-beta",
                input
            )));
        }
        out[i] = p
            .parse::<u64>()
            .map_err(|e| AppError::Internal(format!("Invalid version component {}: {}", p, e)))?;
    }
    Ok(VersionParts {
        core: out,
        is_beta,
    })
}'''

OLD_COMPARE = '''fn compare_version_parts(a: &[u64; 3], b: &[u64; 3]) -> std::cmp::Ordering {
    a[0].cmp(&b[0]).then(a[1].cmp(&b[1])).then(a[2].cmp(&b[2]))
}'''

NEW_COMPARE = '''fn compare_version_parts(a: &VersionParts, b: &VersionParts) -> std::cmp::Ordering {
    a.core[0]
        .cmp(&b.core[0])
        .then(a.core[1].cmp(&b.core[1]))
        .then(a.core[2].cmp(&b.core[2]))
        // 同核心：stable（false）排在 beta（true）之后，也就是 stable 更新
        .then(b.is_beta.cmp(&a.is_beta))
}'''

OLD_TEST_IMPORT = '''mod tests {
    use super::compute_file_sha256;
'''

NEW_TEST_IMPORT = '''mod tests {
    use super::{compare_versions, compute_file_sha256};

    #[test]
    fn version_channel_ordering() {
        use std::cmp::Ordering;

        assert_eq!(
            compare_versions("0.2.15", "0.2.15-beta").unwrap(),
            Ordering::Greater
        );
        assert_eq!(
            compare_versions("0.2.15-beta", "0.2.15").unwrap(),
            Ordering::Less
        );
        assert_eq!(
            compare_versions("0.2.16-beta", "0.2.15").unwrap(),
            Ordering::Greater
        );
        assert!(compare_versions("0.2.15-rc1", "0.2.15").is_err());
    }
'''

for old, new, label, marker in [
    (OLD_PARSE, NEW_PARSE, "parse", "struct VersionParts"),
    (OLD_COMPARE, NEW_COMPARE, "compare", "fn compare_version_parts(a: &VersionParts"),
    (OLD_TEST_IMPORT, NEW_TEST_IMPORT, "tests", "version_channel_ordering"),
]:
    if marker in text:
        print(f"[SKIP] {label}")
        continue
    count = text.count(old)
    if count != 1:
        sys.exit(f"[FAIL] {label}: matched {count} times")
    text = text.replace(old, new, 1)
    print(f"[OK] {label}")

open(path, "w", encoding="utf-8", newline="\n").write(text)
print("版本通道补丁完成")
