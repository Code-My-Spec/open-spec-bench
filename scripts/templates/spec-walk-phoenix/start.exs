# Points the dev app at its own walk database, creates and migrates it, then serves like mix phx.server.
# The app and its repo are read from the project: the first of its :ecto_repos.
app = Mix.Project.config()[:app]
repo = app |> Application.get_env(:ecto_repos, []) |> List.first() || raise "#{app} has no :ecto_repos"
sqlite? = repo.__adapter__() |> inspect() |> String.contains?("SQLite")
db = if sqlite?, do: System.fetch_env!("WALK_SQLITE"), else: System.fetch_env!("WALK_DB")
repo_cfg = Application.get_env(app, repo) |> Keyword.put(:database, db)
Application.put_env(app, repo, repo_cfg, persistent: true)

case repo.__adapter__().storage_up(repo_cfg) do
  :ok -> IO.puts("created #{db}")
  {:error, :already_up} -> IO.puts("#{db} already exists")
  {:error, e} -> raise inspect(e)
end

{:ok, _, _} = Ecto.Migrator.with_repo(repo, &Ecto.Migrator.run(&1, :up, all: true))
Application.put_env(:phoenix, :serve_endpoints, true, persistent: true)
{:ok, _} = Application.ensure_all_started(app)
IO.puts("serving on #{System.get_env("PORT")}")
