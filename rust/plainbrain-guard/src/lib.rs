//! Rust port of Plainbrain `plainbrain/inbox_guard.py` (public product semantics).

use regex::Regex;
use serde_json::{json, Map, Value};
use std::env;
use std::path::{Path, PathBuf};
use std::sync::OnceLock;

fn as_plugin() -> bool {
    env::var("CLAUDE_PLUGIN_ROOT")
        .ok()
        .map(|s| !s.trim().is_empty())
        .unwrap_or(false)
}

fn dirs_home() -> Option<PathBuf> {
    env::var_os("USERPROFILE")
        .or_else(|| env::var_os("HOME"))
        .map(PathBuf::from)
}

fn recorded_folder() -> Option<PathBuf> {
    let marker = dirs_home()?.join(".plainbrain");
    let named = std::fs::read_to_string(marker).ok()?.trim().to_string();
    if named.is_empty() {
        return None;
    }
    let folder = PathBuf::from(named);
    if folder.is_dir() {
        Some(folder)
    } else {
        None
    }
}

fn find_checkout(start: &Path) -> Option<PathBuf> {
    let mut cur = start.to_path_buf();
    for _ in 0..12 {
        if cur.join("scripts").join("brain.py").is_file()
            || cur.join(".plainbrain-folder").is_file()
        {
            return Some(cur);
        }
        if !cur.pop() {
            break;
        }
    }
    None
}

fn is_packaged() -> bool {
    if env::var("PLAINBRAIN_PACKAGED").ok().as_deref() == Some("1") {
        return true;
    }
    if let Ok(exe) = env::current_exe() {
        if let Some(parent) = exe.parent() {
            if parent.join("_assets").join("AGENTS.md").is_file() {
                return true;
            }
            // Binary shipped under rust/plainbrain-guard/bin is not packaged unless pointer-only.
            if find_checkout(parent).is_some() {
                return false;
            }
        }
    }
    as_plugin()
}

fn global_mode() -> bool {
    as_plugin() || is_packaged()
}

fn home() -> Option<PathBuf> {
    // Match plainbrain.home.resolve_global_root: BRAIN_ROOT only for plugin/packaged.
    // A clone guards itself whatever BRAIN_ROOT says.
    if global_mode() {
        if let Ok(named) = env::var("BRAIN_ROOT") {
            let named = named.trim();
            if !named.is_empty() {
                let folder = PathBuf::from(named);
                if folder.is_dir() {
                    return Some(folder);
                }
            }
        }
        return recorded_folder();
    }
    if let Ok(exe) = env::current_exe() {
        if let Some(parent) = exe.parent() {
            if let Some(root) = find_checkout(parent) {
                return Some(root);
            }
        }
    }
    if let Ok(cwd) = env::current_dir() {
        if let Some(root) = find_checkout(&cwd) {
            return Some(root);
        }
    }
    None
}

fn inbox_path() -> PathBuf {
    home()
        .unwrap_or_else(|| PathBuf::from(".not-set-up"))
        .join("INBOX.md")
}

fn registry_path() -> PathBuf {
    inbox_path()
        .parent()
        .unwrap_or_else(|| Path::new(".not-set-up"))
        .join("REGISTRY.md")
}

fn reason() -> String {
    let home_posix = home()
        .unwrap_or_else(|| PathBuf::from("."))
        .to_string_lossy()
        .replace('\\', "/");
    if is_packaged() {
        "Do not edit INBOX.md. Append with: \
         plainbrain capture --repo <repo-name> --today YYYY-MM-DD --text \"one sentence\". \
         Remove an accepted triage line with: plainbrain inbox-drop --line \"<exact line>\""
            .into()
    } else {
        let script = home()
            .map(|h| h.join("scripts").join("brain.py"))
            .unwrap_or_else(|| PathBuf::from("scripts/brain.py"))
            .to_string_lossy()
            .replace('\\', "/");
        format!(
            "Do not edit INBOX.md. Append with: \
             python \"{script}\" capture --root \"{home}\" --repo <repo-name> \
             --today YYYY-MM-DD --text \"one sentence\". \
             Remove an accepted triage line with: python \"{script}\" inbox-drop --root \"{home}\" --line \"<exact line>\"",
            script = script,
            home = home_posix
        )
    }
}

fn registry_reason() -> String {
    let home_posix = home()
        .unwrap_or_else(|| PathBuf::from("."))
        .to_string_lossy()
        .replace('\\', "/");
    if is_packaged() {
        "REGISTRY.md changes go through a command after the owner accepts them: \
         plainbrain registry add|update|done|focus|archive ... \
         Edit the file by hand only when no command covers the change and the owner has accepted the exact lines."
            .into()
    } else {
        let script = home()
            .map(|h| h.join("scripts").join("brain.py"))
            .unwrap_or_else(|| PathBuf::from("scripts/brain.py"))
            .to_string_lossy()
            .replace('\\', "/");
        format!(
            "REGISTRY.md changes go through a command after the owner accepts them: \
             python \"{script}\" registry add|update|done|focus|archive --root \"{home}\" ... \
             Edit the file by hand only when no command covers the change and the owner has accepted the exact lines.",
            script = script,
            home = home_posix
        )
    }
}

fn drive_path_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(r"^/([a-zA-Z])/(.*)$").unwrap())
}

fn abs_drive_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(r"^[a-z]:/").unwrap())
}

fn norm(path: &str) -> String {
    let mut text = path.trim().trim_matches(|c| c == '\'' || c == '"').replace('\\', "/");
    if let Some(caps) = drive_path_re().captures(&text) {
        text = format!("{}:/{}", &caps[1], &caps[2]);
    }
    text.to_lowercase()
}

/// Path as the filesystem spells it (`..`, links, Windows short names), matching Python `_real`.
fn real(path: &str) -> String {
    use std::path::{Component, PathBuf};
    let mut text = path.trim().trim_matches(|c| c == '\'' || c == '"').to_string();
    if let Some(caps) = drive_path_re().captures(&text.replace('\\', "/")) {
        text = format!("{}:/{}", &caps[1], &caps[2]);
    }
    // Lexically collapse `.` / `..` first so missing intermediate dirs still compare equal.
    let mut cleaned = PathBuf::new();
    for comp in PathBuf::from(&text).components() {
        match comp {
            Component::ParentDir => {
                cleaned.pop();
            }
            Component::CurDir => {}
            other => cleaned.push(other.as_os_str()),
        }
    }
    match std::fs::canonicalize(&cleaned) {
        Ok(p) => {
            let mut s = p.to_string_lossy().replace('\\', "/");
            if let Some(stripped) = s.strip_prefix("//?/") {
                s = stripped.to_string();
            }
            if let Some(stripped) = s.strip_prefix("//?/UNC/") {
                s = format!("//{stripped}");
            }
            norm(&s)
        }
        Err(_) => norm(&cleaned.to_string_lossy()),
    }
}

fn inbox_key() -> String {
    norm(inbox_path().to_string_lossy().as_ref())
}

fn registry_key() -> String {
    norm(registry_path().to_string_lossy().as_ref())
}

fn root_key() -> String {
    norm(
        inbox_path()
            .parent()
            .unwrap_or_else(|| Path::new(".not-set-up"))
            .to_string_lossy()
            .as_ref(),
    )
}

fn inbox_real() -> String {
    real(inbox_path().to_string_lossy().as_ref())
}

fn registry_real() -> String {
    real(registry_path().to_string_lossy().as_ref())
}

fn root_real() -> String {
    real(
        inbox_path()
            .parent()
            .unwrap_or_else(|| Path::new(".not-set-up"))
            .to_string_lossy()
            .as_ref(),
    )
}

fn write_tools() -> &'static [&'static str] {
    &[
        "write",
        "delete",
        "strreplace",
        "searchreplace",
        "editnotebook",
        "edit",
        "notebookedit",
        "tabwrite",
        "applypatch",
        "writetofile",
        "replacefilecontent",
        "multireplacefilecontent",
        "developertexteditor",
    ]
}

fn read_tools() -> &'static [&'static str] {
    &["read", "grep", "glob", "semanticsearch", "tabread"]
}

fn shell_tools() -> &'static [&'static str] {
    &[
        "bash",
        "powershell",
        "shell",
        "runterminalcmd",
        "terminal",
        "runcommand",
        "execcommand",
        "developershell",
    ]
}

fn path_keys() -> &'static [&'static str] {
    &[
        "path",
        "file_path",
        "filepath",
        "target_file",
        "targetfile",
        "file",
        "notebook_path",
    ]
}

fn patch_file_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| {
        Regex::new(r"(?m)^\*\*\* (?:(?:Add|Update|Delete) File|Move to): (.+?)\s*$").unwrap()
    })
}

fn write_words_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| {
        // No lookaround (regex crate). .NET write APIs listed positively instead of (?!read...).
        Regex::new(
            r"(?i)\b(set-content|out-file|add-content|clear-content|remove-item|copy-item|move-item|del|erase|rm|cp|mv|copy|move|ren|tee|truncate|new-item|ni|set-item|rename-item|rni)\b|\[(?:system\.)?io\.(?:file|fileinfo)\]::(?:write|append|create|replace|move|copy|delete|set)|\[(?:system\.)?io\.(?:streamwriter|filestream)\]::|\bnew-object\s+(?:system\.)?io\.(?:streamwriter|filestream)\b|\bperl\s+(-\S*\s+)*-\S*i|\bsed\s+(-\S*\s+)*-i|\bgit\s+(checkout|restore|reset|stash|clean)\b",
        )
        .expect("write_words_re")
    })
}

fn redirect_inbox_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(r#"(?i)>\s*["']?\S*inbox\.md"#).unwrap())
}

fn redirect_registry_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(r#"(?i)>\s*["']?\S*registry\.md"#).unwrap())
}

fn quoted_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(r#""(?:[^"\\]|\\.)*"|'[^']*'"#).unwrap())
}

fn chain_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(r"[;&|<>`\n]|\$\(").unwrap())
}

fn own_command_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| {
        Regex::new(
            r#"(?i)^\s*(?:(?:\S*python\S*|py)(?:\s+-\S+)*\s+\S*brain\.py|"(?:[^"]*[/\\])?plainbrain(?:\.exe)?"|'(?:[^']*[/\\])?plainbrain(?:\.exe)?'|(?:[^\s"']*[/\\])?plainbrain(?:\.exe)?)\s+(capture|inbox-drop|for-repo|registry)(\s|$)"#,
        )
        .unwrap()
    })
}

fn cwd_of(payload: &Value) -> String {
    for key in ["cwd", "working_directory", "working_dir"] {
        if let Some(v) = payload.get(key).and_then(|v| v.as_str()) {
            if !v.trim().is_empty() {
                return v.to_string();
            }
        }
    }
    if let Some(roots) = payload.get("workspace_roots").and_then(|v| v.as_array()) {
        if roots.len() == 1 {
            if let Some(s) = roots[0].as_str() {
                return s.to_string();
            }
        }
    }
    String::new()
}

fn is_target(path: &str, cwd: &str, target_key: &str, target_real: &str) -> bool {
    let key = norm(path);
    let target_name = Path::new(target_key)
        .file_name()
        .and_then(|s| s.to_str())
        .unwrap_or("");
    if home().is_none()
        || Path::new(&key)
            .file_name()
            .and_then(|s| s.to_str())
            .map(|n| n != target_name)
            .unwrap_or(true)
    {
        return false;
    }
    if abs_drive_re().is_match(&key) || key.starts_with('/') {
        return key == target_key || real(path) == target_real;
    }
    if cwd.is_empty() {
        return !global_mode();
    }
    let joined = format!("{}/{}", cwd.trim_end_matches('/'), key).replace("/./", "/");
    if norm(&joined) == target_key {
        return true;
    }
    let as_given = path.trim().trim_matches(|c| c == '\'' || c == '"');
    real(&format!("{}/{}", cwd.trim_end_matches(['/', '\\']), as_given)) == target_real
}

fn is_inbox(path: &str, cwd: &str) -> bool {
    is_target(path, cwd, &inbox_key(), &inbox_real())
}

fn is_registry(path: &str, cwd: &str) -> bool {
    is_target(path, cwd, &registry_key(), &registry_real())
}

fn shell_path_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(r#""([^"]*)"|'([^']*)'|([^\s"'<>|;&()=]+)"#).unwrap())
}

fn mentions(command: &str, cwd: &str, target_key: &str, target_real: &str) -> bool {
    let lowered = command.replace('\\', "/").to_lowercase();
    let name = Path::new(target_key)
        .file_name()
        .and_then(|s| s.to_str())
        .unwrap_or("")
        .to_lowercase();
    if home().is_none() || !lowered.contains(&name) {
        return false;
    }
    if norm(&lowered).contains(target_key) {
        return true;
    }
    if cwd.is_empty() {
        return !global_mode();
    }
    if norm(cwd).trim_end_matches('/') == root_key().trim_end_matches('/')
        || real(cwd) == root_real()
    {
        return true;
    }
    for caps in shell_path_re().captures_iter(command) {
        let token = caps
            .get(1)
            .or_else(|| caps.get(2))
            .or_else(|| caps.get(3))
            .map(|m| m.as_str())
            .unwrap_or("");
        if norm(token).ends_with(&name) && is_target(token, cwd, target_key, target_real) {
            return true;
        }
    }
    false
}

fn collect_paths(obj: &Value, found: &mut Vec<String>) {
    match obj {
        Value::Object(map) => {
            for (key, value) in map {
                if path_keys().contains(&key.to_lowercase().as_str()) {
                    if let Some(s) = value.as_str() {
                        found.push(s.to_string());
                    }
                } else {
                    collect_paths(value, found);
                }
            }
        }
        Value::Array(items) => {
            for value in items {
                collect_paths(value, found);
            }
        }
        _ => {}
    }
}

fn cursor_deny() -> Value {
    json!({
        "permission": "deny",
        "agent_message": reason(),
        "user_message": "Blocked an edit to INBOX.md. Capture appends; it does not rewrite the file.",
    })
}

fn claude_deny() -> Value {
    json!({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason(),
        }
    })
}

fn cursor_ask() -> Value {
    json!({
        "permission": "ask",
        "agent_message": registry_reason(),
        "user_message": "The agent wants to edit REGISTRY.md directly. Allow only if you accepted these exact lines.",
    })
}

fn claude_ask() -> Value {
    json!({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": registry_reason(),
        }
    })
}

fn brain_py_end_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(r"(?i)(?:^|[/\\])brain\.py$").unwrap())
}

fn py_flags_quoted_script_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(r#"^(?:\s+-\S+)*\s+(?:"([^"]*)"|'([^']*)')"#).unwrap())
}

fn py_exe_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    // Consuming whitespace (regex crate has no lookahead).
    RE.get_or_init(|| Regex::new(r"(?i)^(?:\S*python\S*|py)\s+").unwrap())
}

/// Match optional python flags + quoted/unquoted brain.py + subcommand (Python `_match_python_brain`).
fn match_python_brain(tail: &str) -> bool {
    if let Some(m) = py_flags_quoted_script_re().captures(tail) {
        let script = m.get(1).or_else(|| m.get(2)).map(|x| x.as_str()).unwrap_or("");
        if m.get(1).is_some() && (script.contains("$(") || script.contains('`')) {
            return false;
        }
        if !brain_py_end_re().is_match(script) {
            return false;
        }
        let rest = quoted_re().replace_all(&tail[m.get(0).unwrap().end()..], "\"\"");
        let probe = format!("python brain.py{rest}");
        return own_command_re().is_match(&probe) && !chain_re().is_match(&rest);
    }
    let rest = quoted_re().replace_all(tail, "\"\"");
    let bare = format!("python{rest}");
    own_command_re().is_match(&bare) && !chain_re().is_match(&bare)
}

fn own_command(command: &str) -> bool {
    let mut text = command.trim().to_string();
    if let Some(stripped) = text.strip_prefix("&").map(str::trim_start) {
        text = stripped.to_string();
    }
    // Hidden $(...) / backticks inside double quotes are a second command.
    for caps in quoted_re().captures_iter(&text) {
        let q = &caps[0];
        if q.starts_with('"') && (q.contains("$(") || q.contains('`')) {
            return false;
        }
    }
    if let Some(caps) = exe_quote_re().captures(&text) {
        let path = caps.get(1).or_else(|| caps.get(2)).map(|m| m.as_str()).unwrap_or("");
        let rest = quoted_re().replace_all(&text[caps.get(0).unwrap().end()..], "\"\"");
        let joined = format!("{}{}", &caps[0], rest);
        if own_command_re().is_match(&joined) {
            return !chain_re().is_match(&rest);
        }
        if !path.to_lowercase().contains("python") {
            return false;
        }
        return match_python_brain(&text[caps.get(0).unwrap().end()..]);
    }
    if let Some(m) = py_exe_re().find(&text) {
        return match_python_brain(&text[m.end()..]);
    }
    let bare = quoted_re().replace_all(&text, "\"\"");
    own_command_re().is_match(&bare) && !chain_re().is_match(&bare)
}

fn exe_quote_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(r#"^"([^"]*)"|^'([^']*)'"#).unwrap())
}

fn py_node_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(r"(?i)\b(python|py|node)\b").unwrap())
}

fn write_call_re() -> &'static Regex {
    static RE: OnceLock<Regex> = OnceLock::new();
    RE.get_or_init(|| Regex::new(r"(?i)\bopen\s*\(|\.write|writefile|\bunlink\(").unwrap())
}

fn writes(command: &str, redirect: &Regex) -> bool {
    let lowered = command.to_lowercase();
    let scrubbed = quoted_re().replace_all(command, "\"\"");
    if write_words_re().is_match(&scrubbed) || redirect.is_match(command) {
        return true;
    }
    py_node_re().is_match(&lowered) && write_call_re().is_match(&lowered)
}

fn shell(command: &str, claude: bool, cwd: &str) -> Value {
    let allow = if claude {
        json!({})
    } else {
        json!({"permission": "allow"})
    };
    let inbox = mentions(command, cwd, &inbox_key(), &inbox_real());
    let registry = mentions(command, cwd, &registry_key(), &registry_real());
    if !(inbox || registry) || own_command(command) {
        return allow;
    }
    if inbox && writes(command, redirect_inbox_re()) {
        return if claude { claude_deny() } else { cursor_deny() };
    }
    if registry && writes(command, redirect_registry_re()) {
        return if claude { claude_ask() } else { cursor_ask() };
    }
    allow
}

pub fn decide(payload: &Value) -> Value {
    let Some(obj) = payload.as_object() else {
        return json!({"permission": "allow"});
    };

    if let Some(call) = obj.get("toolCall").and_then(|v| v.as_object()) {
        return antigravity(payload, call);
    }
    if obj.get("event").and_then(|v| v.as_str()) == Some("PreToolUse")
        && !obj.contains_key("hook_event_name")
    {
        return goose(payload);
    }

    let claude = obj.get("hook_event_name").and_then(|v| v.as_str()) == Some("PreToolUse");
    let cwd = cwd_of(payload);

    if let Some(command) = obj.get("command").and_then(|v| v.as_str()) {
        if !obj.contains_key("tool_name") && !obj.contains_key("tool_input") {
            return shell(command, claude, &cwd);
        }
    }

    let tool = obj
        .get("tool_name")
        .or_else(|| obj.get("tool"))
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .replace('_', "")
        .to_lowercase();
    let tool_input = obj.get("tool_input");

    if shell_tools().contains(&tool.as_str()) {
        if let Some(command) = tool_input
            .and_then(|v| v.get("command"))
            .and_then(|v| v.as_str())
        {
            return shell(command, claude, &cwd);
        }
    }

    let mut found: Vec<String> = Vec::new();
    collect_paths(payload, &mut found);
    if let Some(patch) = tool_input
        .and_then(|v| v.get("command"))
        .and_then(|v| v.as_str())
    {
        if patch.contains("*** Begin Patch") {
            for caps in patch_file_re().captures_iter(patch) {
                found.push(caps[1].to_string());
            }
        }
    }

    let allow = if claude {
        json!({})
    } else {
        json!({"permission": "allow"})
    };
    let inbox = found.iter().any(|p| is_inbox(p, &cwd));
    let registry = found.iter().any(|p| is_registry(p, &cwd));
    if !(inbox || registry) || read_tools().contains(&tool.as_str()) {
        return allow;
    }
    let writing = write_tools().contains(&tool.as_str())
        || ["write", "edit", "delete", "patch"]
            .iter()
            .any(|part| tool.contains(part));
    if !writing {
        return allow;
    }
    if inbox {
        return if claude { claude_deny() } else { cursor_deny() };
    }
    if claude {
        claude_ask()
    } else {
        cursor_ask()
    }
}

fn antigravity(payload: &Value, call: &Map<String, Value>) -> Value {
    let mut name = call
        .get("name")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .to_string();
    let args = call.get("args").and_then(|v| v.as_object());
    let roots = payload.get("workspacePaths");
    let mut cwd = args
        .and_then(|a| a.get("Cwd"))
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .to_string();
    if cwd.is_empty() {
        if let Some(arr) = roots.and_then(|v| v.as_array()) {
            if arr.len() == 1 {
                if let Some(s) = arr[0].as_str() {
                    cwd = s.to_string();
                }
            }
        }
    }
    let command = args
        .and_then(|a| a.get("CommandLine").or_else(|| a.get("command")))
        .and_then(|v| v.as_str());

    let tool_input = if let Some(command) = command {
        name = "run_command".to_string();
        json!({"command": command})
    } else {
        Value::Object(args.cloned().unwrap_or_default())
    };

    let verdict = decide(&json!({
        "hook_event_name": "PreToolUse",
        "tool_name": name,
        "tool_input": tool_input,
        "cwd": cwd,
    }));
    if verdict
        .pointer("/hookSpecificOutput/permissionDecision")
        .and_then(|v| v.as_str())
        == Some("deny")
    {
        json!({"decision": "deny", "reason": reason()})
    } else {
        // Antigravity has no ask; registry stays an AGENTS.md instruction.
        json!({"decision": "allow"})
    }
}

fn goose(payload: &Value) -> Value {
    let name = payload
        .get("tool_name")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .to_string();
    let tool_input = payload
        .get("tool_input")
        .cloned()
        .unwrap_or_else(|| json!({}));
    let compact = name.replace('_', "").to_lowercase();
    if compact == "developertexteditor"
        && tool_input.get("command").and_then(|v| v.as_str()) == Some("view")
    {
        return json!({});
    }
    let verdict = decide(&json!({
        "hook_event_name": "PreToolUse",
        "tool_name": name,
        "tool_input": tool_input,
        "cwd": cwd_of(payload),
    }));
    if verdict
        .pointer("/hookSpecificOutput/permissionDecision")
        .and_then(|v| v.as_str())
        == Some("deny")
    {
        json!({"decision": "block", "reason": reason()})
    } else {
        json!({})
    }
}

pub fn reason_text() -> String {
    reason()
}

/// Codex does not support permissionDecision ask — treat as allow.
pub fn decide_for_argv(payload: &Value, argv: &[String]) -> Value {
    let mut result = decide(payload);
    if argv.iter().any(|a| a == "--codex")
        && result
            .pointer("/hookSpecificOutput/permissionDecision")
            .and_then(|v| v.as_str())
            == Some("ask")
    {
        result = json!({});
    }
    result
}
