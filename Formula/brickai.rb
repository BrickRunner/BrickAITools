class Brickai < Formula
  include Language::Python::Virtualenv

  desc "AI Engineering & Creative Studio OS (CLI, MCP Control Plane, Local Web UI)"
  homepage "https://github.com/BrickRunner/BrickAITools"
  url "https://github.com/BrickRunner/BrickAITools/archive/refs/tags/v5.0.0.tar.gz"
  # Placeholder sha256: update with `curl -sL <url> | shasum -a 256` after tagging v5.0.0.
  sha256 "1489b451d78fefcfdcc7d5dbf0f132e15c49e0d75001cdf9161fa729c388d032"
  license "MIT"
  head "https://github.com/BrickRunner/BrickAITools.git", branch: "main"

  depends_on "python@3.12"

  def install
    virtualenv_install_with_resources
    pkgshare.install "manifests", "schemas", "bootstrap", "domains", "policies", "skills", "workflows"
  end

  test do
    assert_match "brickai 5.0.0", shell_output("#{bin}/brickai --version")
    html = shell_output("#{bin}/brickai ui --dump-html")
    assert_match "<main", html
    assert_match "BrickAITools", html
  end
end
