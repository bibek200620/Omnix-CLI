use std::process::{Command, Stdio};

#[test]
fn bare_launch_with_redirected_io_prints_help() {
    let output = Command::new(env!("CARGO_BIN_EXE_omnix"))
        .env("TERM", "xterm-256color")
        .stdin(Stdio::null())
        .output()
        .expect("run the native launcher");

    assert!(
        output.status.success(),
        "launcher failed: {}",
        String::from_utf8_lossy(&output.stderr)
    );
    assert!(String::from_utf8_lossy(&output.stdout).contains("Usage: omnix"));
}

#[test]
fn invalid_workspace_prints_the_supplied_path() {
    let temp = tempfile::tempdir().unwrap();
    let missing = temp.path().join(r"Missing\Café");
    let output = Command::new(env!("CARGO_BIN_EXE_omnix"))
        .args(["tui", "--plain", "--workspace"])
        .arg(&missing)
        .output()
        .expect("run the native launcher");

    assert!(!output.status.success());
    let error = String::from_utf8_lossy(&output.stderr);
    assert!(
        error.contains(&format!("Could not open workspace '{}'", missing.display())),
        "{error}"
    );
}
