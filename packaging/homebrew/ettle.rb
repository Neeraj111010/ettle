# Homebrew formula for ettle: a DRAFT, not published to any tap.
#
# Before it can be used:
#   1. tag a release and fill in url and sha256 below;
#   2. generate the dependency resources with `brew update-python-resources ettle`
#      (pydantic-core builds with Rust, so keep `depends_on "rust" => :build`);
#   3. test with `brew install --build-from-source ./packaging/homebrew/ettle.rb`.

class Ettle < Formula
  include Language::Python::Virtualenv

  desc "Typed, git-native project state for robotics, with gate checks and an MCP server"
  homepage "https://github.com/darg-labs/ettle"
  url "https://github.com/darg-labs/ettle/archive/refs/tags/v0.1.0.tar.gz"
  sha256 "PLACEHOLDER_SHA256"
  license any_of: ["MIT", "Apache-2.0"]

  depends_on "rust" => :build
  depends_on "libyaml"
  depends_on "python@3.12"

  # resource blocks for pydantic, pydantic-core, annotated-types, typing-extensions,
  # typing-inspection and pyyaml go here (see step 2 above).

  def install
    virtualenv_install_with_resources
  end

  test do
    system bin/"ettle", "init", testpath/"ws"
    assert_path_exists testpath/"ws/ettle.yaml"
    output = shell_output("#{bin}/ettle --root #{testpath}/ws projects --json")
    assert_match "\"ok\": true", output
  end
end
