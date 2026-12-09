//! Plugins: providers that describe themselves, so they can be turned on
//! without writing a `[[provider]]` block.
//!
//! A provider in ~/.config/doit/providers or /usr/lib/doit/providers declares
//! itself with one line near the top:
//!
//! ```text
//! # doit-plugin = { description = "…", prefix = "= ", live = true, icon = "…", default = true }
//! ```
//!
//! Which are on is kept in ~/.config/doit/plugins.toml, which doit writes
//! (`?` in the launcher, or `doit --enable/--disable NAME`). It also wins over
//! `[[provider]]` blocks, so those can be turned off the same way.

use crate::config::{ProviderConfig, config_dir};
use anyhow::{Context, Result};
use serde::Deserialize;
use std::path::{Path, PathBuf};

pub const SYSTEM_DIR: &str = "/usr/lib/doit/providers";

#[derive(Debug, Clone)]
pub struct Plugin {
    pub cfg: ProviderConfig,
    pub description: Option<String>,
    /// Shown in the `?` list; not a fallback icon for the provider's items.
    pub icon: Option<String>,
    pub enabled: bool,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Meta {
    name: Option<String>,
    description: Option<String>,
    prefix: Option<String>,
    #[serde(default)]
    live: bool,
    icon: Option<String>,
    #[serde(default)]
    default: bool,
}

/// The `# doit-plugin = {…}` line among the first lines of a file, if any.
fn read_meta(path: &Path) -> Option<Meta> {
    use std::io::Read;
    let mut head = vec![0u8; 4096];
    let n = std::fs::File::open(path).ok()?.read(&mut head).ok()?;
    let head = String::from_utf8_lossy(&head[..n]);
    let line = head.lines().take(20).find_map(|l| l.strip_prefix("# doit-plugin"))?;
    let t: toml::Table = toml::from_str(&format!("m{line}")).ok()?;
    t.get("m")?.clone().try_into().ok()
}

fn dirs() -> Vec<PathBuf> {
    vec![config_dir().join("providers"), SYSTEM_DIR.into()]
}

fn state_path() -> PathBuf {
    config_dir().join("plugins.toml")
}

fn load_state() -> toml::Table {
    std::fs::read_to_string(state_path()).ok().and_then(|s| toml::from_str(&s).ok()).unwrap_or_default()
}

/// The command's program, without a path: what a plugin file is called.
fn program(exec: &str) -> &str {
    let first = exec.split_whitespace().next().unwrap_or("");
    first.rsplit('/').next().unwrap_or(first)
}

/// Every provider doit knows of: config.toml's, then discovered plugins,
/// each with whether it's on.
pub fn catalog(configured: &[ProviderConfig]) -> Vec<Plugin> {
    let state = load_state();
    let on = |name: &str| state.get(name).and_then(|v| v.as_bool());
    let mut found: Vec<(String, Meta)> = vec![];
    for dir in dirs() {
        let Ok(rd) = std::fs::read_dir(&dir) else { continue };
        let mut files: Vec<_> = rd.flatten().map(|e| e.path()).filter(|p| p.is_file()).collect();
        files.sort();
        for path in files {
            let Some(file) = path.file_name().and_then(|f| f.to_str()).map(String::from) else { continue };
            if found.iter().any(|(f, _)| *f == file) {
                continue; // your own copy wins over the bundled one
            }
            if let Some(m) = read_meta(&path) {
                found.push((file, m));
            }
        }
    }
    let mut out: Vec<Plugin> = vec![];
    for p in configured {
        let meta = found.iter().find(|(f, m)| m.name.as_deref().unwrap_or(f) == p.name || f == program(&p.exec));
        out.push(Plugin {
            cfg: p.clone(),
            description: p.description.clone().or_else(|| meta.and_then(|(_, m)| m.description.clone())),
            icon: p.icon.clone().or_else(|| meta.and_then(|(_, m)| m.icon.clone())),
            enabled: on(&p.name).unwrap_or(true),
        });
    }
    for (file, m) in found {
        let name = m.name.clone().unwrap_or_else(|| file.clone());
        if out.iter().any(|p| p.cfg.name == name || program(&p.cfg.exec) == file) {
            continue;
        }
        out.push(Plugin {
            enabled: on(&name).unwrap_or(m.default),
            cfg: ProviderConfig {
                name,
                exec: file,
                prefix: m.prefix,
                live: m.live,
                default: false,
                icon: None,
                description: None,
            },
            description: m.description,
            icon: m.icon,
        });
    }
    out
}

/// Turn a provider on or off for every later launch.
pub fn set_enabled(name: &str, on: bool) -> Result<()> {
    let mut state = load_state();
    state.insert(name.into(), toml::Value::Boolean(on));
    let path = state_path();
    std::fs::create_dir_all(config_dir())?;
    let body = toml::to_string(&state)?;
    let text = format!("# Which modes are on. doit writes this: `?` in the launcher, or doit --enable/--disable.\n{body}");
    let tmp = path.with_extension("toml.tmp");
    std::fs::write(&tmp, text).with_context(|| format!("writing {}", tmp.display()))?;
    std::fs::rename(&tmp, &path).with_context(|| format!("writing {}", path.display()))?;
    Ok(())
}

/// How a trigger reads in a list: a trailing space shown as ␣.
pub fn show_prefix(p: &str) -> String {
    match p.strip_suffix(' ') {
        Some(rest) => format!("{rest}␣"),
        None => p.to_string(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn meta_line() {
        let dir = std::env::temp_dir().join(format!("doit-meta-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let f = dir.join("calc");
        std::fs::write(&f, "#!/bin/sh\n# doit-plugin = { prefix = \"w \", live = true, default = true }\necho\n").unwrap();
        let m = read_meta(&f).unwrap();
        assert_eq!(m.prefix.as_deref(), Some("w "));
        assert!(m.live && m.default);
        std::fs::write(&f, "#!/bin/sh\necho\n").unwrap();
        assert!(read_meta(&f).is_none());
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn programs() {
        assert_eq!(program("~/.config/doit/providers/niri-windows --switcher"), "niri-windows");
        assert_eq!(program("calc"), "calc");
        assert_eq!(show_prefix("w "), "w␣");
    }
}
