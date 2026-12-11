defmodule EmailHarvester.Extract do
  @moduledoc "Email and external-link extraction from HTML."

  @email_re ~r/[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}/
  @mailto_re ~r/href=["']mailto:([^"'?&]+)/i

  @blocklist_re ~r/@(example|sentry|wixpress|schema|fiverr|upwork|google|facebook|twitter|instagram|linkedin|youtube|apple|icloud)\./i
  @noreply_re ~r/@(noreply|no-reply|postmaster|abuse|mailer-daemon)\b/i

  # Template/placeholder addresses that appear in gig descriptions and
  # footers — never real inboxes.
  @placeholder_re ~r/@(yourname|name|firstname|lastname|user|someone|example|company|domain|email)\.(com|net|org|io)\b/i
  @placeholder_local ~r/^(yourname|firstname|lastname|user|someone|example|name)@/i

  @skip_domains ~w(
    fiverr.com upwork.com facebook.com twitter.com instagram.com
    linkedin.com youtube.com google.com apple.com wixpress.com sentry.io
    fiverr-res.cloudinary.com cloudinary.com forter.com fiverrcdn.com
    pinterest.com reddit.com tiktok.com x.com medium.com
  )

  @asset_exts ~w(
    .png .jpg .jpeg .gif .svg .webp .ico .css .js .woff .woff2 .ttf
    .mp4 .pdf .json .xml .map .zip .gz
  )

  @doc """
  Returns `{emails, external_links}` found in `html`.
  `base_url` decides what counts as an external link.
  """
  @spec from_html(String.t(), String.t()) :: {MapSet.t(String.t()), MapSet.t(String.t())}
  def from_html(html, base_url) do
    emails =
      (mailto_emails(html) ++ regex_emails(html))
      |> Enum.map(&clean/1)
      |> Enum.filter(&plausible?/1)
      |> MapSet.new()

    {emails, external_links(html, base_url)}
  end

  @doc "All http(s) links in a string (used for snippets too)."
  @spec links(String.t()) :: [String.t()]
  def links(text) when is_binary(text) do
    Regex.scan(~r/href=["'](https?:\/\/[^"'#]+)/i, text)
    |> Enum.map(fn [_, url] -> url end)
  end

  def links(_), do: []

  defp mailto_emails(html) do
    Regex.scan(@mailto_re, html) |> Enum.map(fn [_, e] -> e end)
  end

  defp regex_emails(html) do
    Regex.scan(@email_re, html) |> Enum.map(fn [e] -> e end)
  end

  defp external_links(html, base_url) do
    base_domain = base_url |> URI.parse() |> Map.get(:host, "") |> strip_www()

    Regex.scan(~r/href=["'](https?:\/\/[^"'#]+)/i, html)
    |> Enum.map(fn [_, url] -> url end)
    |> Enum.reject(fn url ->
      domain = url |> URI.parse() |> Map.get(:host, "") |> strip_www()
      path = ((url |> URI.parse() |> Map.get(:path)) || "") |> String.downcase()

      domain == "" or domain == base_domain or
        Enum.any?(@skip_domains, &String.ends_with?(domain, &1)) or
        Enum.any?(@asset_exts, &String.ends_with?(path, &1))
    end)
    |> Enum.map(&String.split(&1, "?") |> hd())
    |> MapSet.new()
  end

  defp strip_www(host), do: String.replace_prefix(host, "www.", "")

  defp clean(raw) do
    raw
    |> String.trim()
    |> String.trim(".,;:()<>\"'")
    |> String.downcase()
  end

  defp plausible?(email) do
    Regex.match?(@email_re, email) and not Regex.match?(@blocklist_re, email) and
      not Regex.match?(@noreply_re, email) and
      not Regex.match?(@placeholder_re, email) and
      not Regex.match?(@placeholder_local, email)
  end
end
