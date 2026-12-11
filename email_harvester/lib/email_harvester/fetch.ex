defmodule EmailHarvester.Fetch do
  @moduledoc """
  HTTP fetching with a browser-like fingerprint via Req.

  Marketplace domains (upwork/fiverr) 403 plain HTTP clients, so on failure
  this falls back to the existing Playwright fetcher (scrape_marketplace.py),
  which runs a real Chrome window and passes their bot checks.
  """

  @ua "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) " <>
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

  @browser_script """
  import sys
  from scrape_marketplace import get_page
  sys.stdout.write(get_page(sys.argv[1], int(sys.argv[2])))
  """

  @spec get(String.t(), keyword()) :: {:ok, String.t()} | {:error, term()}
  def get(url, opts) do
    timeout = Keyword.get(opts, :timeout_ms, 30_000)
    delay = Keyword.get(opts, :delay, 1.0)
    fallback? = Keyword.get(opts, :browser_fallback, true)

    Process.sleep(round(delay * 1000))

    case http_get(url, timeout) do
      {:ok, html} ->
        {:ok, html}

      {:error, reason} when fallback? ->
        IO.puts(:stderr, "  plain HTTP #{inspect(reason)} -> browser fallback")
        browser_get(url, timeout)

      {:error, reason} ->
        {:error, reason}
    end
  end

  defp http_get(url, timeout) do
    req =
      Req.new(
        url: url,
        receive_timeout: timeout,
        connect_options: [transport_opts: [timeout: timeout]],
        headers: [
          {"user-agent", @ua},
          {"accept", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"},
          {"accept-language", "en-US,en;q=0.9"}
        ],
        redirect: true
      )

    case Req.request(req) do
      {:ok, %Req.Response{status: status, body: body}} when status in 200..299 ->
        cond do
          is_binary(body) -> {:ok, body}
          is_map(body) -> {:error, :non_html_body}
          true -> {:error, {:unexpected_body, inspect(body) |> String.slice(0, 200)}}
        end

      {:ok, %Req.Response{status: status}} ->
        {:error, {:http_status, status}}

      {:error, reason} ->
        {:error, reason}
    end
  end

  defp browser_get(url, timeout) do
    project_root = Path.expand("..", File.cwd!())
    python = Path.join(project_root, ".venv/bin/python")

    if File.exists?(python) do
      args = ["-c", @browser_script, url, Integer.to_string(timeout)]

      case System.cmd(python, args,
             cd: project_root,
             stderr_to_stdout: true
           ) do
        {out, 0} when byte_size(out) > 500 -> {:ok, out}
        {out, _} -> {:error, {:browser_failed, String.slice(out, -300, 300)}}
      end
    else
      {:error, :no_browser_fallback}
    end
  rescue
    e -> {:error, {:browser_failed, Exception.message(e)}}
  end
end
