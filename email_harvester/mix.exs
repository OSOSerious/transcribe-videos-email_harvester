defmodule EmailHarvester.MixProject do
  use Mix.Project

  def project do
    [
      app: :email_harvester,
      version: "0.1.0",
      elixir: "~> 1.19",
      start_permanent: Mix.env() == :prod,
      escript: [main_module: EmailHarvester.CLI],
      deps: deps()
    ]
  end

  # Run "mix help compile.app" to learn about applications.
  def application do
    [
      extra_applications: [:logger]
    ]
  end

  # Run "mix help deps" to learn about dependencies.
  defp deps do
    [
      {:req, "~> 0.5"},
      {:floki, "~> 0.37"},
      {:csv, "~> 2.3"}
    ]
  end
end
