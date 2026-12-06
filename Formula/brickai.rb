class Brickai < Formula
  include Language::Python::Virtualenv

  desc "AI Engineering & Creative Studio OS (CLI, MCP Control Plane, Local Web UI)"
  homepage "https://github.com/BrickRunner/BrickAITools"
  url "https://github.com/BrickRunner/BrickAITools/archive/refs/tags/v5.0.0.tar.gz"
  sha256 "79f81653f927b39732aef9fb6cd0c370ff7ed0a71bb80480ef40e4b10ca0381d"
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
