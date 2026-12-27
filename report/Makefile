MAIN := main
TEXBIN := /home/luorome/texlive/2026/bin/x86_64-linux
export PATH := $(TEXBIN):$(PATH)

.PHONY: all clean figures

all: $(MAIN).pdf

$(MAIN).pdf: $(MAIN).tex config/style.tex config/metadata.tex config/fontfix.tex references.bib
	latexmk -xelatex -interaction=nonstopmode -halt-on-error -file-line-error $(MAIN).tex

figures:
	/usr/bin/python3 scripts/generate_report_assets.py

clean:
	latexmk -C $(MAIN).tex
	rm -f $(MAIN).bbl $(MAIN).run.xml
