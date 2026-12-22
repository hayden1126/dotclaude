"""hooks/outward-guard.sh: a deploy or a write to a remote database asks, publishing a package is
refused, and dry runs, local forms and reads pass. No command here runs."""
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOOK = os.path.join(REPO, "hooks", "outward-guard.sh")
MODULE = os.path.join(REPO, "hooks", "outward_guard.py")

spec = importlib.util.spec_from_file_location("outward_guard", MODULE)
O = importlib.util.module_from_spec(spec)
spec.loader.exec_module(O)

ASKS = """wrangler deploy
npx wrangler deploy
npx --yes wrangler@4.154.0 deploy --config server/wrangler.jsonc
npx -p wrangler wrangler deploy
pnpm dlx wrangler@latest deploy
pnpm exec wrangler deploy
pnpm wrangler deploy
yarn wrangler deploy
npm exec -- wrangler deploy
bunx wrangler rollback
bun x wrangler rollback
./node_modules/.bin/wrangler deploy
wrangler --config f.toml deploy
wrangler --verbose deploy
wrangler versions deploy
wrangler pages deploy dist
wrangler secret put KEY
wrangler d1 execute db --remote --command "select 1"
wrangler d1 migrations apply db --remote
npx wrangler "$verb"
vercel
vercel --prod
vercel ./site
npx vercel deploy
vercel env rm KEY
netlify deploy --prod
npx netlify-cli deploy
firebase deploy --only hosting
npx firebase-tools deploy
fly deploy
flyctl secrets set A=b
railway up
heroku config:set A=b
gcloud run deploy web --image x
gcloud beta run deploy web
gcloud app deploy --version v2
gcloud --project p --quiet run deploy web
npm run --silent deploy
npm run -s deploy
npm --prefix server run deploy
npm run cf-deploy
bun run --bun deploy
pnpm --filter web exec wrangler deploy
npm --prefix server exec wrangler deploy
yarn run wrangler deploy
bun run wrangler deploy
yarn workspace web deploy
yarn workspace web wrangler deploy
vercel project rm app
vercel domains rm example.com
vercel --cwd dev deploy
vercel --token abc --prod
gcloud --project p app deploy
eas submit -p ios
eas build --auto-submit
gh workflow run deploy.yml
gh release create v1
gh repo edit --visibility public
npm run deploy
npm run deploy:prod
pnpm run site:deploy
yarn deploy
bun run deploy
supabase db push
npx --yes supabase db push
supabase db reset --linked
supabase migration up --db-url "$URL"
supabase functions deploy f
supabase secrets set A=b
prisma migrate deploy
npx prisma db push
drizzle-kit push
psql -h db.example.com -c "select 1"
psql -hdb.example.com
psql -Ath db.example.com
psql -U me --host=db.example.com mydb
psql postgresql://u:p@db.example.com:5432/x
psql "host=db.example.com dbname=x"
psql "postgresql://u@localhost/x?host=db.example.com"
psql -h localhost,db.example.com
psql "$DATABASE_URL" -Atc "select 1"
psql service=prod
PGHOST=db.example.com psql
cd app && npm run build && npx wrangler deploy
bash -c "wrangler deploy"
timeout 60 wrangler deploy
echo $(wrangler deploy)
wrangler r2 bucket delete b
eas deploy --prod
eas update --branch production
eas update:republish --group x
heroku pipelines:promote -a app
heroku run rake db:migrate -a app
fly secrets import
fly machine destroy x
gh release delete v1
npx @railway/cli up
npx @railway/cli@4 up
prisma migrate reset --force
npx prisma migrate resolve --applied x
npx prisma db execute --url postgresql://u@db.example.com/x --file f.sql
npm run deploy --dry-run
npm run --dry-run deploy
npm run deploy --dry-run -- --env production
npm exec wrangler deploy --dry-run
yarn workspaces foreach -A run deploy
bun wrangler deploy
dotenv -e .env.production -- npx prisma migrate deploy
dotenv -e .env wrangler deploy
npx dotenv-cli -e .env -- wrangler deploy
npx cross-env A=1 wrangler deploy
cross-env A=1 B=2 npm run deploy
doppler run -- wrangler deploy
vercel --debug redeploy my-app
pnpm deploy:prod
pnpm --filter web deploy:prod
npm run --workspace web deploy
supabase db query --linked "delete from t"
supabase db query --remote "delete from t"
supabase db query --remote=prod "delete from t"
supabase --debug db query --linked "delete from t"
supabase db reset --remote
supabase db pull
supabase $args
supabase newcommand
supabase --newoption status
supabase db --debug push
cross-env PGHOST=db.example.com psql
dotenv -- psql "host=db.example.com dbname=x"
cross-env A=1 psql "host=db.example.com dbname=x"
dotenv -f .env run -- wrangler deploy
dotenv -f .env run wrangler deploy
dotenv -f .env run -- npx prisma migrate deploy
vercel --cwd build --prod
vercel --cwd=build
vercel --scope ls --prod
vercel env run -- node x.js
vercel api /v1/x
heroku pg:backups:restore b
heroku --app a run bash
firebase dataconnect:sql:migrate
firebase apphosting:rollouts:create b
firebase --project p deploy
gcloud sql databases delete d
gcloud compute instances delete list
gcloud run deploy list
gcloud beta run deploy web
railway variable set A=b
railway run node seed.js
eas env:push
netlify dev --live
netlify init
wrangler dev --remote
wrangler --config f deploy
wrangler --verbose deploy dist
wrangler versions upload
prisma studio
prisma db seed
drizzle-kit studio
fly ssh console
npx supabase@2 db push""".split("\n")

DENIES = """npm publish
npm publish --access public
npm --workspace a publish
pnpm publish
pnpm -r publish
yarn publish
yarn npm publish
bun publish
cargo publish
uv publish
poetry publish
twine upload dist/*
gem push x.gem
cd pkg && npm publish
python3 -m twine upload dist/*
python -W ignore -m twine upload dist/*
uvx twine upload dist/*
uvx --from twine twine upload dist/*
uv run twine upload dist/*
uv tool run twine upload dist/*
pipx run twine upload dist/*
poetry run twine upload dist/*
cargo +nightly publish
yarn workspaces foreach -A npm publish
yarn workspaces foreach --include x npm publish
dotenv -- npm publish""".split("\n")

PASSES = """npx wrangler deploy --dry-run --outdir out
npx wrangler deploy --help
npx --yes wrangler@4.154.0 deploy --config a/b.jsonc --dry-run --outdir out
npx wrangler --version
npx wrangler whoami
npx wrangler deployments list --name x
npx wrangler dev w.js
npx wrangler pages dev dist --port 5404
npx wrangler d1 execute db --local --command "select 1"
npx wrangler d1 execute db --command "select 1"
npx wrangler tail
vercel --version
vercel ls
vercel dev
vercel --debug ls
vercel project ls
vercel env pull
netlify dev
firebase emulators:start
fly logs
gcloud run services describe web
gcloud storage ls gs://x
eas build
gh workflow list
gh run list
gh pr create --draft --title "wrangler deploy"
gh repo view
npx supabase status -o json
npx supabase start
npx supabase stop
npx supabase migration up --local
npx supabase migration up
npx supabase migration list --local
supabase db reset
supabase db push --local
prisma generate
prisma migrate dev
drizzle-kit generate
psql
psql --version
psql mydb
psql -h 127.0.0.1 -p 5455 -U u -d x -At
psql -h localhost
psql -h /var/run/postgresql
psql postgresql://postgres:postgres@127.0.0.1:54322/postgres -Atc "select 1"
psql "postgresql:///x"
psql -c "select 'host=db.example.com'"
npm run build
npm run deployment-docs
npm run build --env deploy
npm --prefix server run build
npm install wrangler
npm view wrangler version
npm pack --dry-run
pnpm publish --dry-run
pnpm deploy --filter a out
npm test
uv run x.py
cargo build
grep -rn "wrangler deploy" .
echo "npm publish"
git commit -m "npm publish"
git log --grep=supabase
npm run deploy -- --dry-run
npm run deploy --help
npm exec wrangler deploy --help
npm exec -- wrangler deploy --dry-run
pnpm run deploy --dry-run
vercel --debug logs my-app
vercel --debug inspect my-app
python3 -m unittest twine upload
python3 run.py -m twine upload
uv run pytest -k twine
uvx ruff check
bun run build
bun install wrangler
dotenv -- npm test
cross-env A=1 wrangler dev
prisma migrate status
eas update:list
heroku logs -a app
pnpm deploy
pnpm -w add -D vercel
pnpm -w add -D deploy-tool
yarn add wrangler
pnpm --filter deploy-app build
npm run --workspace deploy-app build
cargo publish -n
supabase
supabase status -o env
supabase --workdir x status
supabase migration list --linked
supabase db dump --linked -f x.sql
supabase gen types --project-ref p
supabase functions list --project-ref p
supabase db query "select 1"
supabase stop --no-backup
supabase link --project-ref p
supabase test db
wrangler versions list
wrangler --config f deployments list
wrangler -c f dev
wrangler r2 object get b/k --remote
wrangler types
wrangler pages dev dist
vercel --cwd web ls
vercel --cwd=deploy build
vercel --token abc logs x
gcloud config list
gcloud --project p run services list
gcloud beta run services describe web
gcloud storage buckets list
gcloud storage du gs://x
gcloud config set project p
gcloud auth list
gcloud sql instances describe i
firebase --project p projects:list
firebase emulators:exec "npm test"
railway status
railway --service s logs
heroku config -a app
heroku pg:info -a app
netlify status
netlify env:list
eas build:list
flyctl status
fly machine list
prisma db pull
drizzle-kit check
dotenv -f .env run -- npm test
dotenv -- psql "host=localhost dbname=x"
cross-env PGHOST=localhost psql""".split("\n")


class Judge(unittest.TestCase):
    def verdict(self, command):
        out = O.judge({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": "/x"})
        if out:
            self.assertTrue(out[1].startswith("[outward]"), out[1])
        return out and out[0]

    def test_each_command(self):
        for want, commands in (("ask", ASKS), ("deny", DENIES), (None, PASSES)):
            for command in commands:
                with self.subTest(command=command):
                    self.assertEqual(self.verdict(command), want)

    def test_a_publish_wins_over_a_deploy_on_the_same_line(self):
        self.assertEqual(self.verdict("wrangler deploy; npm publish"), "deny")

    def test_the_prompt_never_shows_a_password(self):
        out = O.judge({"tool_name": "Bash", "tool_input": {
            "command": "psql postgresql://u:hunter2@db.example.com/x"}})
        self.assertIn("db.example.com", out[1])
        self.assertNotIn("hunter2", out[1])
        for command in ("vercel --token hunter2 --prod", "npm run deploy -- --token hunter2",
                        "pnpm publish --otp hunter2", "flyctl secrets set A=hunter2"):
            out = O.judge({"tool_name": "Bash", "tool_input": {"command": command}})
            self.assertNotIn("hunter2", out[1])

    def test_the_prompt_never_shows_a_later_word(self):
        for command in ("fly secrets set A=hunter2", "heroku config:set A=hunter2",
                        "netlify env:set KEY hunter2", "supabase $hunter2", "fly secrets set hunter2",
                        "railway api 'hunter2 {}'", "wrangler --token hunter2 deploy"):
            out = O.judge({"tool_name": "Bash", "tool_input": {"command": command}})
            self.assertEqual(out[0], "ask", command)
            self.assertNotIn("hunter2", out[1])
        self.assertIn("`supabase db push`", O.judge(
            {"tool_input": {"command": "supabase db push"}})[1])

    def test_what_can_t_be_read_asks_only_when_it_names_a_tool(self):
        self.assertEqual(self.verdict("wrangler 'deploy"), "ask")
        self.assertEqual(self.verdict("wrangler " + "x" * O.CMD_MAX), "ask")
        self.assertIsNone(self.verdict("ls 'x"))

    def test_a_subagent_and_a_sandbox_off_call_are_judged_too(self):
        for extra, tool_input in (({"agent_id": "a"}, {}),
                                  ({}, {"dangerouslyDisableSandbox": True})):
            out = O.judge({"tool_name": "Bash", **extra,
                           "tool_input": {"command": "wrangler deploy", **tool_input}})
            self.assertEqual(out[0], "ask")


class Settings(unittest.TestCase):
    """The settings line: its prefilter passes every command the module stops, and a missing,
    failed or slow shim asks for what the prefilter passes alone."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="og-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.hooks = os.path.join(self.home, ".claude", "hooks")
        os.makedirs(self.hooks)
        with open(os.path.join(REPO, "settings.json"), encoding="utf-8") as f:
            self.settings = json.load(f)
        (self.hook,) = [h for e in self.settings["hooks"]["PreToolUse"] if e.get("matcher") == "Bash"
                        for h in e["hooks"] if "outward-guard.sh" in h["command"]]

    def run_line(self, command, seps=(", ", ": ")):
        event = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": "/x"},
                           separators=seps)
        p = subprocess.run(["sh", "-c", self.hook["command"]], input=event, text=True,
                           capture_output=True, env=dict(os.environ, HOME=self.home), timeout=20)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"] if p.stdout \
            else None

    def test_a_missing_shim_asks_for_each_command_the_guard_would_stop(self):
        for command in ASKS + DENIES:
            for seps in ((", ", ": "), (",", ":")):
                with self.subTest(command=command, seps=seps):
                    self.assertEqual(self.run_line(command, seps), "ask")
                    self.assertEqual(self.run_line("ls\n" + command, seps), "ask")
        for command in ("ls", "git status", "npm run build", "npm test", "gh pr view 5",
                        "git push origin feat/x", "python3 -m unittest",
                        'git commit -m "release notes"', "kubectl get svc",
                        'echo "please, briefly"',
                        "ls prisma-notes", "git log --grep increase"):
            with self.subTest(command=command):
                self.assertIsNone(self.run_line(command))

    def test_the_installed_shim_answers(self):
        os.symlink(HOOK, os.path.join(self.hooks, "outward-guard.sh"))
        self.assertEqual(self.run_line("wrangler deploy"), "ask")
        self.assertEqual(self.run_line("pnpm publish"), "deny")
        self.assertIsNone(self.run_line("wrangler deploy --dry-run"))

    def test_a_shim_without_its_module_and_a_slow_one_ask(self):
        path = os.path.join(self.hooks, "outward-guard.sh")
        shutil.copy(HOOK, path)
        self.assertEqual(self.run_line("wrangler deploy --dry-run"), "ask")
        with open(path, "w") as f:
            f.write("sleep 30\n")
        self.assertEqual(self.run_line("wrangler deploy --dry-run"), "ask")

    def test_npm_publish_and_the_mcp_routes_have_rules_of_their_own(self):
        rules = self.settings["permissions"]
        self.assertIn("Bash(npm publish*)", rules["deny"])
        self.assertLessEqual({"mcp__*__apply_migration", "mcp__*__deploy_edge_function"},
                             set(rules["ask"]))


if __name__ == "__main__":
    unittest.main()
