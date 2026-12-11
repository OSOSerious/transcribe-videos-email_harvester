defmodule EmailHarvester.CLI do
  @moduledoc "Command-line entry point (escript main module)."

  @spec main([String.t()]) :: :ok
  def main(argv) do
    {opts, _rest, _errors} =
      OptionParser.parse(argv,
        strict: [
          listings: :string,
          limit: :integer,
          timeout_ms: :integer,
          delay: :float,
          no_patterns: :boolean,
          no_mx: :boolean,
          out: :string
        ],
        aliases: [o: :out, l: :limit]
      )

    opts = [
      listings: Keyword.get(opts, :listings, "listings.csv"),
      limit: Keyword.get(opts, :limit, 25),
      timeout_ms: Keyword.get(opts, :timeout_ms, 30_000),
      delay: Keyword.get(opts, :delay, 1.0),
      patterns: !Keyword.get(opts, :no_patterns, false),
      mx: !Keyword.get(opts, :no_mx, false),
      out: Keyword.get(opts, :out, "emails.csv")
    ]

    case EmailHarvester.run(opts) do
      :ok -> :ok
      {:error, _} -> System.halt(1)
    end
  end
end
