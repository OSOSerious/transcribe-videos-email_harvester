defmodule EmailHarvester.Mx do
  @moduledoc "MX-record validation so we never emit unsendable addresses."

  @spec valid?(String.t()) :: boolean()
  def valid?(domain) when is_binary(domain) do
    case System.cmd("dig", ["+short", "+time=3", "+tries=1", "MX", domain],
           stderr_to_stdout: true
         ) do
      {out, 0} -> String.trim(out) != ""
      _ -> false
    end
  rescue
    _ -> false
  end
end
