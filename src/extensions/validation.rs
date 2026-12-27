use super::types::{ExtensionId, ExtensionsConfig};

pub(crate) fn validate_extension_config(
    _id: ExtensionId,
    _config: &ExtensionsConfig,
) -> Result<(), String> {
    Ok(())
}
