"""hooks/outward-guard.sh: a deploy or a write to a remote database asks, publishing a package is
refused, and dry runs, local forms and reads pass. No command here runs."""
import functools
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest import mock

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
npx supabase@2 db push
eas build -p ios -s
wrangler dev -r
npx wrangler@3 kv key put K V --namespace-id x
npx wrangler@^3.90 r2 object delete b/k
npx --cache /tmp/c wrangler deploy
npx --loglevel error wrangler deploy
gh release new v1
gh gist create --public f
gh gist create -p f
gh run rerun
gh run rerun "$id" --failed
gh run rerun --job 99
gh api -X POST repos/o/r/actions/workflows/deploy.yml/dispatches -f ref=main
gh api repos/{owner}/{repo}/actions/workflows/5/dispatches -f ref=main
gh api --method=POST /repos/o/r/dispatches --input b.json
gh api -XPOST repos/o/r/deployments -f ref=main
gh api -XDELETE repos/o/r
gh api repos/o/r/releases -f tag_name=v1
gh api -X DELETE repos/o/r/releases/5
gh api -X PATCH repos/o/r -f visibility=public
gh api -X PATCH repos/o/r -F private=false
gh api -X PATCH repos/o/r --input b.json
gh api -X DELETE repos/o/r
gh api user/repos -f name=x
gh api orgs/o/repos -f name=x -F private=false
gh api gists -F public=true
gh api -X POST repos/o/r/actions/jobs/9/rerun
railway variables --set A=b
pnpm deploy:preview
command -v vercel && vercel --prod
uv run --with x wrangler deploy
railway variables set A=b
railway variables delete A
railway variables --json set A=b
railway variables --service s set A=b
railway --service s variables edit x
railway variable --set A=b
vercel link add
supabase inspect new-thing
npx wrangler@3 r2 object put b/k -f x
gh api -X POST repos/o/r/pages -f build_type=workflow
gh api -X PUT repos/o/r/pages -f cname=x.com
gh api -X POST repos/o/r/actions/runs/5/pending_deployments -f state=approved
gh api -X DELETE repos/o/r/releases/assets/5
gh release delete-asset v1 app.zip
npx wrangler kv key put K V --binding B --local=false
npx wrangler r2 object delete b/k --no-local
npx wrangler dev --tunnel
gh repo new me/x --public""".split("\n")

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
dotenv -- npm publish
npm unpublish pkg@1.0.0
cargo yank --version 1.0.0
gem yank x -v 1
npm deprecate p@1 x
npm dist-tag add p@1 latest
npm dist-tag rm p beta
npm dist-tags add p@1 latest
pnpm unpublish p@1.0.0
pnpm deprecate p@1 x
pnpm dist-tag add p@1 latest""".split("\n")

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
supabase --newoption=x status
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
cross-env PGHOST=localhost psql
command -v vercel
command -v vercel >/dev/null && vercel --version
command -v wrangler vercel
command -V vercel || true
bash -c "command -v vercel"
pnpm deploy:dry
pnpm run deploy:dry
npm run deploy-dry-run
uv run --with supabase seed.py
uvx --with supabase ruff check
fly releases
railway variables
gcloud builds log ID
gcloud compute firewall-rules list
supabase functions download f --project-ref p
npx wrangler@4 kv key put K V --namespace-id x
npx --cache /tmp/c wrangler whoami
npx wrangler@3 --version
npx wrangler@3 dev
npx wrangler@3 types
npx wrangler@3 kv key get K --namespace-id x
npx wrangler@3 kv key put K V --local
npm dist-tag ls p
railway variables --kv
heroku logs -t -a app
heroku apps -t team
npx wrangler build
npx wrangler kv key put K V --binding B --local
npx supabase --log-level debug status
gh repo new me/x --private
railway variables list --json
railway variables --service s
fly logs -a app
fly status --app app
gh api repos/o/r/pages
supabase inspect db bloat --linked
supabase gen types typescript --local
wrangler dev src/w.js --port 8787
eas build -p ios --profile preview
npx -p wrangler cowsay hi
gh gist create f
gh run view 5
gh api repos/o/r
gh api repos/o/r/actions/workflows/deploy.yml/runs
gh api repos/o/r/releases/latest
gh api -X GET repos/o/r/deployments -f per_page=5
gh api -X PATCH repos/o/r -f description=x
gh api -X PATCH repos/o/r -f visibility=private
gh api user/repos -f name=x -F private=true
gh api repos/o/r/issues/5/comments -f body=visibility=public
gh api graphql -f query=x""".split("\n")


# A password manager's command line tool: refused whatever it is told to do.
VAULT = """op
op --version
op --help
op read op://v/i/f
op run -- npm test
op run --env-file=.env -- wrangler deploy --dry-run
op.exe read op://v/i/f
/usr/bin/op vault list
"/mnt/c/Program Files/1Password CLI/op.exe" item get x
OP_ACCOUNT=a op item get x
cd /x && op signin
true; op whoami
eval $(op signin)
KEY=$(op read op://v/i/f)
KEY="$(op read op://v/i/f)" npm test
cat <(op read op://v/i/f)
if op whoami; then ls; fi
op read op://v/i/f | tr -d x
sudo -u me op read x
env -i op read x
timeout 5 op read x
bash -c "op read x"
bash -lc 'cd /x && bw list items'
dotenv -- op read x
uv run op read x
npx op run -- npm test
bw
bw --version
bw --help
bw unlock --raw
bw.exe list items
~/.local/bin/bw get password x
BW_SESSION=x bw list items
export BW_SESSION=$(bw unlock --raw)
npx bw get password x
npx @bitwarden/cli
npx @bitwarden/cli --version
npx -y @bitwarden/cli@2026.1.0 get password x
npx -p @bitwarden/cli bw list items
npm exec -- @bitwarden/cli list items
npm exec @bitwarden/cli -- --version
pnpm dlx @bitwarden/cli list items
pnpm bw list items
yarn bw list items
yarn dlx @bitwarden/cli list items
bunx @bitwarden/cli list items
bun run bw list items
command -v op && op whoami
op() { op read x; }
case $x in op) op read x;; esac
a=($(op read x))
(grep -q 'TOOLS=(' setup.sh; op whoami)
(grep -q 'T=(' f; npx @bitwarden/cli list items)
(echo ';; a'; op whoami)
(cd x && op read y)
(cat x | op read y)
tools=(op bw jq); ls
sudo -u op ls""".split("\n") + [
    "grep -n 'tools=(' install.sh\nop item list\ngrep -n '^)' install.sh",
    "cat > .env <<EOF\nKEY=$(op read op://v/i/f)\nEOF",
    "cat > .env <<-EOF\n\tit's KEY=`bw get password x`\n\tEOF",
    "cat > .env <<EOF\nA=$((1 + 2))\nKEY=$(cat x | op read y)\nEOF",
    "git commit -m \"$(cat <<EOF\nkey $(op read x)\nEOF\n)\"",
    "cat > a <<'EOF'\nx\nEOF\ncat > b <<EOF\n$(op read x)\nEOF"]

VAULT_PASSES = """command -v op
command -v op bw
which op
type bw
echo "op read op://v/i/f"
grep -rn "op read" .
grep -rn bw .
git commit -m "op --version is refused"
git log --grep=bw
ls op
cat docs/op.md
for op in a b; do echo $op; done
op=1; echo $op
case $op in add) ls;; esac
case $x in add) ls;; op) echo hi;; a | bw) ls;; esac
case $x in op) ls;; esac
[[ $t =~ ^(op|bw)$ ]] && ls
op() { echo hi; }
doppler run -p op -- node server.js
python3 calc.py op --version
jq '.op' x.json
op-sync --now
npm install -g @bitwarden/cli
npm view @bitwarden/cli version
npm run op
man bw""".split("\n") + [
    "cat > get.sh <<'EOF'\n#!/bin/sh\nop --version\nbw list items\nEOF",
    "cat > get.sh <<EOF\nop --version\nEOF",
    "case $x in\n  op)\n    ls ;;\n  bw)\n    ls ;;\nesac",
    "case $1 in\n  # 1Password\n  op) echo hi;;\n  'bw') ls;;\nesac",
    "cat > get.sh <<'EOF'\nKEY=$(op read x)\nEOF",
    "cat > get.sh <<'EOF'\nKEY=$(op read x)\nEOF\ngrep -c KEY <<< word",
    "cat > get.sh <<'EOF'\nKEY=$(op read x)\nEOF\necho $((1 << 3))",
    "cat > get.sh <<\\EOF\nKEY=$(op read x)\nEOF",
    "cat > get.sh <<EOF\nKEY=\\$(op read x)\nEOF",
    "cat > a <<'EOF'\n$(op read x)\nEOF\ncat > b <<EOF\n$(date)\nEOF",
    "git commit -m \"$(cat <<'EOF'\nrefuse $(op read x)\nEOF\n)\"",
    "python3 - <<'PY'\nop = 1\nbw = 'bw list items'\nPY"]


class Judge(unittest.TestCase):
    def setUp(self):  # each load compiles the module again, which adds up over these tables
        patch = mock.patch.object(O, "load", functools.cache(O.load))
        patch.start()
        self.addCleanup(patch.stop)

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

    def test_a_password_managers_tool_is_refused_and_its_name_in_text_isn_t(self):
        for want, commands in (("deny", VAULT), (None, VAULT_PASSES)):
            for command in commands:
                with self.subTest(command=command):
                    self.assertEqual(self.verdict(command), want)
        for extra, tool_input in (({"agent_id": "a"}, {}),
                                  ({}, {"dangerouslyDisableSandbox": True})):
            self.assertEqual(O.judge({"tool_name": "Bash", **extra, "tool_input": {
                "command": "op read x", **tool_input}})[0], "deny")

    def test_a_vaults_refusal_says_who_can_run_it_and_shows_no_word_of_the_call(self):
        for command, name in (("op item get hunter2", "`op`"), ("bw unlock hunter2", "`bw`"),
                              ("npx @bitwarden/cli unlock hunter2", "`bw`")):
            text = O.judge({"tool_input": {"command": command}})[1]
            self.assertIn(name, text)
            self.assertIn("his own terminal", text)
            self.assertNotIn("hunter2", text)
            self.assertNotIn("package", text)

    def test_a_long_command_that_names_a_vault_is_read_in_time(self):
        for command in ("op=1 in" + " " * 60000, "op" + " " * 60000, "op|" * 20000,
                        "op=1; " + "$(" * 29000, "op=1; " + "$(cat <<E\n" * 6000,
                        "cat <<EOF\nop " + "$(" * 30000 + "\nEOF",
                        "cat <<EOF\nop " + "$(a) " * 12000 + "\nEOF"):
            start = time.process_time()
            self.verdict(command)
            self.assertLess(time.process_time() - start, 3, command[:20])  # the shim ends at 4 s

    def test_a_vaults_name_in_a_command_that_can_t_be_read_asks(self):
        for command in ("op read 'x", "bw " + "x" * O.CMD_MAX):
            out = O.judge({"tool_input": {"command": command}})
            self.assertEqual(out[0], "ask")
            self.assertIn("password manager", out[1])

    def table(self):
        """(tool, "reads" or "local", the command's words, whether names may follow, the option it
        needs) for each entry of TOOLS."""
        for tool, spec in O.TOOLS.items():
            for kind in ("reads", "local"):
                for verb, (named, needs) in spec.get(kind, {}).items():
                    words = [w.replace(":*", ":zzq") for w in verb]
                    yield tool, kind, words, named, list(needs or ())[:1]

    def test_an_entry_passes_its_command_and_no_longer_one(self):
        for tool, _, words, named, needs in self.table():
            call = [tool, *words, *needs]
            with self.subTest(command=call):
                self.assertIsNone(self.verdict(" ".join(call)))
                spec = O.TOOLS[tool]
                inside = [" ".join([tool, *words, "zzq", *needs])]
                for option in spec.get("bare", ()):
                    inside.append(" ".join([tool, *words, option, "zzq", *needs]))
                    inside.append(" ".join([tool, option, *words, "zzq", *needs]))
                for option in spec.get("value", ()):
                    inside.append(" ".join([tool, *words, option, "v", "zzq", *needs]))
                for longer in inside:  # a word more may be a subcommand that writes
                    self.assertEqual(self.verdict(longer), None if named else "ask", longer)

    def test_an_entry_passes_with_the_options_known_to_be_harmless(self):
        for tool, _, words, _, needs in self.table():
            spec = O.TOOLS[tool]
            options = [[o] for o in spec.get("bare", ())] + [[o, "v"] for o in spec.get("value", ())]
            for option in options:
                for call in ([tool, *words, *option, *needs], [tool, *option, *words, *needs]):
                    with self.subTest(command=call):
                        self.assertIsNone(self.verdict(" ".join(call)))

    def test_a_local_entry_asks_with_an_option_that_sends_it_away(self):
        for tool, kind, words, _, needs in self.table():
            spec = O.TOOLS[tool]
            for option in spec.get("writes", set()) | (spec.get("remote", set())
                                                       if kind == "local" else set()):
                for tail in ([option], *([] if "=" in option else [[option + "=v"]])):
                    with self.subTest(command=[tool, *words, *tail]):
                        self.assertEqual(self.verdict(" ".join([tool, *words, *needs, *tail])),
                                         "ask")

    def test_no_entry_that_takes_names_has_subcommands(self):
        for tool, _, words, named, _ in self.table():
            if named:
                longer = [w for t, _, w, _, _ in self.table()
                          if t == tool and w[:len(words)] == words and w != words]
                self.assertEqual(longer, [], f"{tool} {' '.join(words)}")

    def test_a_publish_wins_over_a_deploy_on_the_same_line(self):
        self.assertEqual(self.verdict("wrangler deploy; npm publish"), "deny")

    def test_the_prompt_never_shows_a_password(self):
        out = O.judge({"tool_name": "Bash", "tool_input": {
            "command": "psql postgresql://u:hunter2@db.example.com/x"}})
        for command in ("psql -h postgresql://u:hunter2@db.example.com/x",
                        "PGHOST=postgresql://u:hunter2@db.example.com/x psql"):
            shown = O.judge({"tool_input": {"command": command}})
            self.assertEqual(shown[0], "ask")
            self.assertNotIn("hunter2", shown[1])
        self.assertIn("db.example.com", out[1])
        self.assertNotIn("hunter2", out[1])
        for command in ("vercel --token hunter2 --prod", "npm run deploy -- --token hunter2",
                        "pnpm publish --otp hunter2", "flyctl secrets set A=hunter2"):
            out = O.judge({"tool_name": "Bash", "tool_input": {"command": command}})
            self.assertNotIn("hunter2", out[1])

    def test_a_rerun_asks_by_what_set_the_run_off(self):
        asked = []

        def lookup(*args):
            asked.append(args[0])
            self.assertGreater(push._END[0], time.monotonic())  # a time limit is set
            return self.event
        push = O.load("push_guard")
        repo = tempfile.mkdtemp(prefix="og-repo-")
        self.addCleanup(shutil.rmtree, repo, True)
        subprocess.run(["git", "init", "-q", repo], check=True)
        subprocess.run(["git", "-C", repo, "remote", "add", "origin",
                        "https://github.com/me/here.git"], check=True)
        with mock.patch.object(push, "gh_api", lookup), \
                mock.patch.object(O, "load", lambda name, load=O.load:
                                  push if name == "push_guard" else load(name)):
            for command, place in (
                    ("gh run rerun 5 --repo o/r --failed", "o/r"),
                    ("gh run rerun --failed -R o/r 5", "o/r"),
                    ("gh run rerun 5 --repo=o/r", "o/r"),
                    ("gh run rerun -R https://github.com/o/r 5", "o/r"),
                    ("GH_REPO=o/r gh run rerun 5", "o/r"),
                    ("gh run rerun 5 --debug", "me/here"),
                    (f"cd {repo} && gh run rerun 5", "me/here"),
                    ("gh api -X POST repos/o/r/actions/runs/5/rerun", "o/r"),
                    ("gh api -X POST repos/o/r/actions/runs/5/rerun-failed-jobs", "o/r"),
                    ("gh api -X POST repos/{owner}/{repo}/actions/runs/5/rerun", "me/here")):
                for self.event, want in ((b"pull_request\n", None), (b"push\n", "ask"),
                                         (b"workflow_dispatch\n", "ask"), (b"", "ask"),
                                         (b"pull_request_target\n", "ask"), (None, "ask")):
                    with self.subTest(command=command, event=self.event):
                        asked.clear()
                        out = O.judge({"tool_input": {"command": command}, "cwd": repo})
                        self.assertEqual(out and out[0], want)
                        self.assertEqual(asked, [f"repos/{place}/actions/runs/5"])
            asked.clear()
            self.event = b"pull_request"
            for command in ("gh run rerun 5 6 -R o/r", "gh run rerun 5 -j 9 -R o/r",
                            "gh run rerun x5", "gh run rerun 5 -R ../x",
                            'gh run rerun 5 -R "$r"', 'cd "$d" && gh run rerun 5'):
                self.assertEqual(self.verdict(command), "ask", command)
            self.assertEqual(asked, [])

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

    def test_a_document_in_a_command_that_can_t_be_parsed_isn_t_a_call(self):
        self.assertIsNone(self.verdict("cat > n.md <<'EOF'\nit's on vercel\nEOF\ngrep 'x"))
        self.assertIsNone(self.verdict('python3 - <<"PY"\nwrangler\nPY\ngrep \'x'))
        for command in ("bash <<'EOF'\nvercel --prod\nEOF\ngrep 'x",
                        "cat <<'EOF' | sh\nvercel --prod\nEOF\ngrep 'x",
                        "cat > n <<'EOF'\nx\nEOF\nvercel --prod 'x",
                        "cat > n <<EOF\n$(vercel --prod)\nEOF\ngrep 'x"):
            self.assertEqual(self.verdict(command), "ask", command)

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

    def test_a_missing_shim_asks_for_a_password_managers_tool(self):
        for command in VAULT:
            for seps in ((", ", ": "), (",", ":")):
                with self.subTest(command=command, seps=seps):
                    self.assertEqual(self.run_line(command, seps), "ask")
                    self.assertEqual(self.run_line("ls\n" + command, seps), "ask")
        for command in ("ls top", "op-sync", "stop it", "ls bwrap", "npm view x"):
            self.assertIsNone(self.run_line(command), command)

    def test_the_installed_shim_refuses_a_password_managers_tool(self):
        os.symlink(HOOK, os.path.join(self.hooks, "outward-guard.sh"))
        for command in ("op --version", "bw --version", "npx @bitwarden/cli --version"):
            self.assertEqual(self.run_line(command), "deny", command)
        self.assertIsNone(self.run_line("cat > get.sh <<'EOF'\nop --version\nEOF"))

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
