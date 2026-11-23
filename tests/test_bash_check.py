from __future__ import annotations

from codingagent.security.bash_check import check_command, review_command


def test_legacy_deny_patterns_still_block() -> None:
    assert check_command("rm -rf /") is not None
    assert check_command("sudo apt install x") is not None
    assert check_command("mkfs.ext4 /dev/sda1") is not None
    assert check_command("ls -la") is None


def test_read_only_blocks_mutations_but_allows_queries() -> None:
    assert review_command("rm -rf build", read_only=True).deny
    assert review_command("git commit -m x", read_only=True).deny
    assert review_command("git push", read_only=True).deny
    assert review_command("echo hi > file.txt", read_only=True).deny
    assert review_command("ls -la", read_only=True).deny is None
    assert review_command("git status", read_only=True).deny is None
    assert review_command("grep -r foo .", read_only=True).deny is None


def test_warns_about_force_recursive_delete() -> None:
    review = review_command("rm -rf ./tmp/cache")
    assert review.deny is None
    assert any("rm -rf" in warning for warning in review.warnings)


def test_warns_about_sed_inplace_and_force_push() -> None:
    assert any("sed -i" in w for w in review_command("sed -i s/a/b/g f.txt").warnings)
    assert any(
        "强制推送" in w for w in review_command("git push origin main --force").warnings
    )
    assert not review_command(
        "git push origin main --force-with-lease"
    ).warnings


def test_warns_about_path_traversal_and_home() -> None:
    warnings = review_command("cat ../../etc/hosts").warnings
    assert any("越界" in w for w in warnings)
    assert any("越界" in w for w in review_command("ls ~/secrets").warnings)


def test_warns_about_shred_and_kill_nine() -> None:
    assert any("shred" in w for w in review_command("shred secret.key").warnings)
    assert any("kill -9" in w for w in review_command("kill -9 1234").warnings)


def test_warns_about_bad_chmod_mode() -> None:
    warnings = review_command("chmod 788 file").warnings
    assert any("八进制权限" in w for w in warnings)
    assert review_command("chmod 755 file").warnings == []


def test_pipeline_segments_are_reviewed_separately() -> None:
    review = review_command("cat f.txt | grep x | rm -rf /tmp/x", read_only=True)
    assert review.deny is not None


def test_unclosed_quote_is_warning_not_denial() -> None:
    review = review_command("echo 'unterminated")
    assert review.deny is None
    assert any("引号" in w for w in review.warnings)


def test_empty_command_is_denied() -> None:
    assert review_command("   ").deny
