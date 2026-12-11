use plainbrain_guard::{decide_for_argv, reason_text};
use serde_json::{json, Value};
use std::env;
use std::io::{self, Read, Write};

fn read_stdin_json() -> Value {
    let mut raw = String::new();
    let _ = io::stdin().read_to_string(&mut raw);
    if raw.trim().is_empty() {
        return json!({});
    }
    serde_json::from_str(raw.trim_start_matches('\u{feff}')).unwrap_or_else(|_| json!({}))
}

fn hook_exit_code(payload: &Value, result: &Value, reason: &str) -> i32 {
    let _ = io::stdout().write_all(serde_json::to_string(result).unwrap_or_else(|_| "{}".into()).as_bytes());
    let is_pre = payload.get("hook_event_name").and_then(|v| v.as_str()) == Some("PreToolUse")
        || payload.get("event").and_then(|v| v.as_str()) == Some("PreToolUse");
    if !is_pre || payload.get("toolCall").is_some() {
        return 0;
    }
    let claude_deny = result
        .pointer("/hookSpecificOutput/permissionDecision")
        .and_then(|v| v.as_str())
        == Some("deny");
    let goose_block = matches!(
        result.get("decision").and_then(|v| v.as_str()),
        Some("deny") | Some("block")
    );
    if claude_deny || goose_block {
        eprintln!("{reason}");
        2
    } else {
        0
    }
}

fn main() {
    let argv: Vec<String> = env::args().collect();
    let payload = read_stdin_json();
    let result = decide_for_argv(&payload, &argv);
    let reason = reason_text();
    std::process::exit(hook_exit_code(&payload, &result, &reason));
}
