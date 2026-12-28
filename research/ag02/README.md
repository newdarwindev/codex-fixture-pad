# AG02 · TrickAndTreatRouter

An offline English intent comparison for short fictional requests. The classifier returns a category and an uncertainty state. Everything here runs independently of the fixture-pad plugin. It has no device, mail, provider or dispatch integration.

**Current decision — hold.** The intake contained zero independently released cases. All three CPU implementations ran on software fixtures. There is no independently measured quality result or paid comparison.

- [Taxonomy and classifier choices](TAXONOMY.md)
- [Benchmark decision and measured engineering evidence](BENCHMARK.md)
- [Evaluation register, accounting, replay and review contracts](PROTOCOL.md)

## Run without dependencies

From the repository root on macOS or Linux, use Python 3.9 or newer. Choose a private output parent on an approved volume outside any Git checkout. The example creates an isolated temporary parent. Use a retained parent for research records.

```sh
cd research/ag02
umask 077
out=$(mktemp -d)
python3 -B -m ag02 freeze --input empty.json --out "$out/frozen" --max-cases 0
python3 -B -m ag02 plan --frozen "$out/frozen" --out "$out/plan"
python3 -B -m ag02 run --input empty.json --frozen "$out/frozen" --out "$out/rules"
python3 -B -m ag02 verify "$out/rules"
python3 -B -m unittest discover -s tests -v
```

The empty run preserves zero counts, missing cohorts, null performance measures and a hold decision. An exit status of zero means the requested processing succeeded. Read the decision separately. Malformed input, failed storage checks and tampered evidence stop with status 2. Every output directory must be new.

## Exercise the CPU classifiers

The optional dependencies and the model are installed separately. These setup commands download only public packages and the two fixed model files. Supply already verified local copies instead in an offline environment. The [upstream model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) identifies the encoder and license. The [pinned revision](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/1110a243fdf4706b3f48f1d95db1a4f5529b4d41) is fixed by SHA-256 checks in the loader.

```sh
uv venv --python 3.12 "$out/venv"
py="$out/venv/bin/python"
uv pip install --python "$py" --only-binary :all: -r requirements-cpu.txt
encoder="$out/minilm"
mkdir "$encoder"
base=https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/1110a243fdf4706b3f48f1d95db1a4f5529b4d41
curl -q -fLsS --proto '=https' "$base/onnx/model.onnx" -o "$encoder/model.onnx"
curl -q -fLsS --proto '=https' "$base/tokenizer.json" -o "$encoder/tokenizer.json"
export AG02_MINILM="$encoder"
"$py" -B -m unittest discover -s tests -v
PYTHONPATH=. "$py" -B tests/fixtures.py "$out/test-only.json"
"$py" -B -m ag02 freeze --input "$out/test-only.json" --out "$out/test-freeze" --max-cases 9
"$py" -B -m ag02 run --input "$out/test-only.json" --frozen "$out/test-freeze" \
  --lexical --minilm "$encoder" --out "$out/test-run"
"$py" -B -m ag02 verify "$out/test-run"
PYTHONPATH=. "$py" -B tests/cpu_probe.py "$encoder" --rounds 20
```

The test register carries `synthetic-test` throughout. The eight software fixtures plus one repeat exercise all three engines, making 27 local predictions. The probe times a separate fixed loop. Neither result supplies human labels, a quality floor or authority to spend. The optional CPU tests skip when their dependencies or model files are absent.

## Use released evaluation evidence

Use only an independently released register following the [protocol](PROTOCOL.md). No training data belongs in this directory. The freeze binds the reviewed data, case-family partition, approval records, acceptance criteria, taxonomy and source-code hash. Keep the source register private and unchanged between steps.

```sh
"$py" -B -m ag02 freeze --input "$register" --out "$out/released" --max-cases "$limit"
"$py" -B -m ag02 run --input "$register" --frozen "$out/released" \
  --lexical --minilm "$encoder" --out "$out/local"
"$py" -B -m ag02 verify "$out/local"
"$py" -B -m ag02 review --run "$out/local" --reviews "$opinions" --out "$out/review"
```

Reviewers receive only `blind.jsonl` and the independently supplied case material. Keep `responses.jsonl` and the model mapping away from reviewers until their decisions are frozen. Retain the review file, its hash and the complete evidence directories outside Git.

## Developer checks

From this directory, run the plugin regression tests with `python3 -B -m unittest discover -s ../../tests -v`. Optional verification tools can be installed in the same private environment.

```sh
uv pip install --python "$py" coverage==7.10.7 ruff==0.14.2
export COVERAGE_FILE="$out/coverage"
"$py" -B -m coverage run --branch --source=ag02 -m unittest discover -s tests -v
"$py" -B -m coverage report -m
"$out/venv/bin/ruff" check .
"$out/venv/bin/ruff" format --check --line-length 110 ag02 tests
```
