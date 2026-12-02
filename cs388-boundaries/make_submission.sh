#!/usr/bin/env bash
# Build cs388-submission.zip for the course submission.
# Includes: code, configs, prompts, frozen cases, results summaries, paper source, PDF.
# Excludes: .env, .venv, __pycache__, raw reply files, LaTeX build files, video files.
set -euo pipefail

cd "$(dirname "$0")"

ZIP="cs388-submission.zip"
rm -f "$ZIP"

# Regenerate tables and figure to ensure they match committed results
echo "==> Regenerating tables and figures..."
python paper/neurips/make_tables.py
python paper/neurips/make_fig_e3.py

# Compile the paper
echo "==> Compiling paper..."
cd paper/neurips
if command -v tectonic &>/dev/null; then
    tectonic main.tex
elif command -v pdflatex &>/dev/null; then
    pdflatex -interaction=nonstopmode main.tex
    bibtex main
    pdflatex -interaction=nonstopmode main.tex
    pdflatex -interaction=nonstopmode main.tex
else
    echo "WARNING: No LaTeX compiler found. Skipping PDF compilation."
fi
cd ../..

echo "==> Building $ZIP..."
zip -r "$ZIP" \
    src/ \
    data/ \
    prompts/ \
    tests/ \
    paper/ \
    config*.toml \
    requirements.txt \
    HYPOTHESES.md \
    README.md \
    make_submission.sh \
    results/*/scored.csv \
    results/*/numbers.md \
    results/*/smoke_review.txt \
    results/*/hand_check.csv \
    results/open-models.json \
    results/open-model-scout-size.json \
    -x "**/__pycache__/*" \
    -x "**/.DS_Store" \
    -x "paper/neurips/*.aux" \
    -x "paper/neurips/*.bbl" \
    -x "paper/neurips/*.blg" \
    -x "paper/neurips/*.log" \
    -x "paper/neurips/*.out" \
    -x "paper/neurips/*.fls" \
    -x "paper/neurips/*.fdb_latexmk" \
    -x "paper/neurips/tmp*.tmp" \
    -x "**/*.mp4" \
    -x "**/*.mov" \
    -x "**/*.avi" \
    -x "**/*.mkv"

echo ""
echo "==> Contents:"
zipinfo -1 "$ZIP" | head -80
echo "..."
echo ""
echo "==> Total files: $(zipinfo -1 "$ZIP" | wc -l | tr -d ' ')"
echo "==> Size: $(du -h "$ZIP" | cut -f1)"

# Safety checks
echo ""
echo "==> Safety checks:"
if zipinfo -1 "$ZIP" | grep -q '\.env$'; then
    echo "  FAIL: .env found in ZIP!"
    exit 1
else
    echo "  OK: no .env"
fi

if zipinfo -1 "$ZIP" | grep -q 'results/.*/raw/'; then
    echo "  FAIL: raw reply files found in ZIP!"
    exit 1
else
    echo "  OK: no raw reply files"
fi

if zipinfo -1 "$ZIP" | grep -qE '\.(mp4|mov|avi|mkv)$'; then
    echo "  FAIL: video files found in ZIP!"
    exit 1
else
    echo "  OK: no video files"
fi

echo ""
echo "Done. $ZIP is ready for submission."
