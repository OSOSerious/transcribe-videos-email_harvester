defmodule EmailHarvesterTest do
  use ExUnit.Case
  doctest EmailHarvester

  test "greets the world" do
    assert EmailHarvester.hello() == :world
  end
end
