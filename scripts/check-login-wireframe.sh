#!/usr/bin/env bash
set -euo pipefail
FILE="/Users/kietnguyen/Documents/New project/wireframes/login-desktop.html"

assert_contains() {
  local needle="$1"
  if ! rg -Fq "$needle" "$FILE"; then
    echo "Missing expected content: $needle" >&2
    exit 1
  fi
}

assert_contains "Đăng nhập tài khoản học MochiMochi"
assert_contains "Đăng nhập với G+"
assert_contains "Đăng nhập với Apple"
assert_contains "Nhập email tài khoản học"
assert_contains "Nhập chính xác mật khẩu của bạn"
assert_contains "Đăng nhập"
assert_contains "Quên mật khẩu?"
assert_contains "Tạo tài khoản học mới"

echo "Wireframe checks passed"
