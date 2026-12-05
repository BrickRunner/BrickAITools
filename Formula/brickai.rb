class Brickai < Formula
  include Language::Python::Virtualenv

  desc "AI Engineering & Creative Studio OS (CLI, MCP Control Plane, Local Web UI)"
  homepage "https://github.com/BrickRunner/BrickAITools"
  url "https://github.com/BrickRunner/BrickAITools/archive/refs/tags/v3.0.0.tar.gz"
  # Replace with the SHA-256 of the v3.0.0 GitHub release tarball when tagging.
  sha256 "0000000000000000000000000000000000000000000000000000000000000000"
  license "MIT"
  head "https://github.com/BrickRunner/BrickAITools.git", branch: "main"

  depends_on "python@3.12"

  def install
    virtualenv_install_with_resources
    pkgshare.install "manifests", "schemas", "bootstrap", "domains", "policies", "skills", "workflows"
  end

  test do
    assert_match "brickai 3.0.0", shell_output("#{bin}/brickai --version")
    html = shell_output("#{bin}/brickai ui --dump-html")
    assert_match "<main", html
    assert_match "BrickAITools", html
  end
end
