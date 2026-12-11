defmodule EmailHarvester do
  @moduledoc """
  Harvests contact addresses published on public web pages.

  Pipeline (mirrors find_emails.py):
    1. Seed URLs from listings.csv (seller profiles, links in snippets).
    2. Fetch each seed, extract emails (mailto + plain text) and external
       website links sellers point to.
    3. One hop deeper on those sites: homepage + /contact + /about + /about-us.
    4. Validate each domain has MX records (dig) so bounces don't burn
       sender reputation.
    5. Optionally append pattern guesses (info@, hello@, contact@) marked
       kind=pattern — unverified by definition.
  """

  alias EmailHarvester.{Fetch, Extract, Mx}

  @contact_paths ["/contact", "/about", "/about-us"]

  @spec run(map()) :: :ok | {:error, term()}
  def run(opts) do
    listings = Keyword.fetch!(opts, :listings)
    limit = Keyword.get(opts, :limit, 25)
    out = Keyword.get(opts, :out, "emails.csv")
    patterns? = Keyword.get(opts, :patterns, true)
    mx? = Keyword.get(opts, :mx, true)

    seeds = listings |> load_seeds() |> Enum.take(limit)
    IO.puts(:stderr, "#{length(seeds)} seed URLs from #{listings}")

    # Pass 1: seeds.
    {seed_hits, external} =
      Enum.reduce(seeds, {[], MapSet.new()}, fn url, {hits, ext} ->
        IO.puts(:stderr, "[seed] #{url}")

        case Fetch.get(url, opts) do
          {:ok, html} ->
            {emails, links} = Extract.from_html(html, url)
            {Enum.map(emails, &{&1, url, "published"}) ++ hits,
             Enum.reduce(links, ext, &MapSet.put(&2, &1))}

          {:error, reason} ->
            IO.puts(:stderr, "  fetch failed: #{url} (#{inspect(reason)})")
            {hits, ext}
        end
      end)

    # Pass 2: one hop — the sellers' own sites, contact/about pages first.
    site_hits =
      external
      |> Enum.sort()
      |> Enum.flat_map(&site_pages/1)
      |> Enum.flat_map(fn page ->
        IO.puts(:stderr, "[site] #{page}")

        case Fetch.get(page, opts) do
          {:ok, html} ->
            {emails, _} = Extract.from_html(html, page)
            Enum.map(emails, &{&1, page, "published"})

          {:error, reason} ->
            IO.puts(:stderr, "  fetch failed: #{page} (#{inspect(reason)})")
            []
        end
      end)

    hits = Enum.uniq_by(seed_hits ++ site_hits, &elem(&1, 0))

    # MX validation per domain (cached).
    mx_cache =
      if mx? do
        hits
        |> Enum.map(fn {email, _, _} -> email |> String.split("@") |> List.last() end)
        |> Enum.uniq()
        |> Map.new(fn d -> {d, Mx.valid?(d)} end)
      else
        %{}
      end

    # Pattern guesses on domains that already have a published address and
    # a valid MX — marked kind=pattern, never presented as verified.
    pattern_hits =
      if patterns? do
        hits
        |> Enum.map(fn {email, _, _} -> email |> String.split("@") |> List.last() end)
        |> Enum.uniq()
        |> Enum.flat_map(fn d ->
          if Map.get(mx_cache, d, false) do
            for pat <- ["info", "hello", "contact"], do: {"#{pat}@#{d}", "(pattern guess for #{d})", "pattern"}
          else
            []
          end
        end)
      else
        []
      end

    all = Enum.uniq_by(hits ++ pattern_hits, &elem(&1, 0))

    if all == [] do
      IO.puts(:stderr, "no emails found")
      {:error, :no_emails}
    else
      rows =
        all
        |> Enum.map(fn {email, source, kind} ->
          domain = email |> String.split("@") |> List.last()
          mx_state = if mx?, do: (if mx_cache[domain], do: "yes", else: "no"), else: ""

          %{
            email: email,
            domain: domain,
            source_url: source,
            kind: kind,
            mx_ok: mx_state
          }
        end)
        |> Enum.sort_by(fn r -> {r.kind != "published", r.domain, r.email} end)

      write_csv(out, rows)

      pub = Enum.count(rows, &(&1.kind == "published"))
      pat = length(rows) - pub
      sendable = Enum.count(rows, &(&1.mx_ok in ["yes", ""]))

      IO.puts(:stderr,
        "wrote #{length(rows)} emails -> #{out} (#{pub} published, #{pat} pattern-guesses, #{sendable} with MX)"
      )

      :ok
    end
  end

  # -- helpers -------------------------------------------------------------

  defp load_seeds(listings) do
    listings
    |> read_csv()
    |> Enum.flat_map(fn row ->
      snippet_links =
        row
        |> Map.get("snippet", "")
        |> Extract.links()

      [row["seller_url"], row["url"] | snippet_links]
    end)
    |> Enum.map(&String.trim(&1 || ""))
    |> Enum.filter(&String.starts_with?(&1, "http"))
    |> Enum.uniq()
  end

  defp site_pages(root) do
    base = String.trim_trailing(root, "/")
    [base | Enum.map(@contact_paths, &(base <> &1))]
  end

  defp read_csv(path) do
    rows =
      path
      |> File.stream!()
      |> CSV.decode()
      |> Enum.map(fn
        {:ok, row} -> row
        {:error, _} -> []
      end)
      |> Enum.reject(&(&1 == []))

    [header | rest] = rows
    keys = header

    Enum.map(rest, fn row ->
      keys |> Enum.zip(row) |> Map.new()
    end)
  end

  defp write_csv(path, rows) do
    keys = [:email, :domain, :source_url, :kind, :mx_ok]

    body =
      [
        Enum.map_join(keys, ",", &to_string/1)
        | Enum.map(rows, fn r -> Enum.map_join(keys, ",", &csv_field(Map.fetch!(r, &1))) end)
      ]
      |> Enum.join("\n")

    File.write!(path, body <> "\n")
  end

  defp csv_field(v) do
    s = to_string(v)

    if String.contains?(s, [",", "\"", "\n"]) do
      "\"" <> String.replace(s, "\"", "\"\"") <> "\""
    else
      s
    end
  end
end
