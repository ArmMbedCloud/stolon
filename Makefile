# nucloud entrypoint: isolated Docker targets
NUCLOUD_TARGETS := help images prereqs install all build image sbom test report-send report-status inventory-send report-check setup tags tags-check test-timings smoke image-load stage-check kubeconfig running deploy deploy-only push run clean
# REPORT defaults to [nucloud] report in the untracked .izlocal, else the central trackHammer https://trackhammer.cortex.izuma.io.
# REPORT=<url or path> on the command line or in the environment wins; REPORT= turns reporting off.
ifeq ($(origin REPORT),undefined)
REPORT := $(shell python3 -c 'import pathlib,sys; toml=__import__("tomllib" if sys.version_info >= (3,11) else "tomli"); p=pathlib.Path(".izlocal"); print(toml.loads(p.read_text()).get("nucloud",{}).get("report","https://trackhammer.cortex.izuma.io") if p.is_file() else "https://trackhammer.cortex.izuma.io")' 2>/dev/null)
endif
ifeq ($(strip $(NATIVE)$(filter-out $(NUCLOUD_TARGETS),$(MAKECMDGOALS))),)
include Makefile.nucloud
else
PROJDIR=$(dir $(realpath $(firstword $(MAKEFILE_LIST))))

# change to project dir so we can express all as relative paths
$(shell cd $(PROJDIR))

REPO_PATH=github.com/sorintlab/stolon

VERSION ?= $(shell scripts/git-version.sh)

LD_FLAGS="-w -X $(REPO_PATH)/cmd.Version=$(VERSION)"

$(shell mkdir -p bin )


.PHONY: all
all: build

.PHONY: build
build: sentinel keeper proxy stolonctl

.PHONY: test
test: build
	./test

.PHONY: sentinel keeper proxy stolonctl docker

keeper:
	GO111MODULE=on go build -ldflags $(LD_FLAGS) -o $(PROJDIR)/bin/stolon-keeper $(REPO_PATH)/cmd/keeper

sentinel:
	CGO_ENABLED=0 GO111MODULE=on go build -ldflags $(LD_FLAGS) -o $(PROJDIR)/bin/stolon-sentinel $(REPO_PATH)/cmd/sentinel

proxy:
	CGO_ENABLED=0 GO111MODULE=on go build -ldflags $(LD_FLAGS) -o $(PROJDIR)/bin/stolon-proxy $(REPO_PATH)/cmd/proxy

stolonctl:
	CGO_ENABLED=0 GO111MODULE=on go build -ldflags $(LD_FLAGS) -o $(PROJDIR)/bin/stolonctl $(REPO_PATH)/cmd/stolonctl

.PHONY: docker
docker:
	if [ -z $${PGVERSION} ]; then echo 'PGVERSION is undefined'; exit 1; fi; \
	if [ -z $${TAG} ]; then echo 'TAG is undefined'; exit 1; fi; \
	docker build --build-arg PGVERSION=${PGVERSION} -t ${TAG} -f examples/kubernetes/image/docker/Dockerfile .

# Functional suite (tests/README.md). tests/tools/func.sh documents TARGET, TARGET_IMAGE, CASES, K and WORKERS.
FUNC = tests/tools/func.sh
.PHONY: func-help func-up func-down func-smoke func-test func-compare func-coverage func-ops-coverage func-inventory-sync func-inventory-check func-baseline func-discrepancy-check

func-help: ## List the functional suite targets
	@awk -F':.*## ' '/^func-[a-z-]+:.*## /{printf "  %-24s %s\n", $$1, $$2}' Makefile

func-up: ## Build the images and start the local stack
	$(FUNC) up

func-down: ## Remove the stack's containers, networks and volumes
	$(FUNC) down

func-smoke: ## Run the harness cases against the running stack
	$(FUNC) smoke

func-test: ## Run the suite (CASES=ctl,spec K=<expression> TARGET=<name> WORKERS=<n>)
	$(FUNC) test

func-compare: ## Compare two result sets (A=<dir> B=<dir>; default: tests/expected and tests/results/local)
	python3 tests/tools/compare.py $(or $(A),tests/expected) $(or $(B),tests/results/local)

func-baseline: ## Run the suite and compare with tests/expected (UPDATE=1: replace tests/expected with the results)
	$(FUNC) baseline

func-discrepancy-check: ## Check tests/docs/discrepancies.md against tests/expected
	python3 tests/tools/discrepancies.py

func-coverage: ## Run the suite on the instrumented build and report statement coverage (COVERSET=<name>: into its own report)
	$(FUNC) coverage

func-ops-coverage: ## Report operations with a passing case (RESULTS=<dir>)
	python3 tests/tools/inventory.py ops-coverage --results $(or $(RESULTS),tests/results/local)

func-inventory-sync: ## Fill the inventory's Cases column from tests/docs/cases.tsv
	python3 tests/tools/inventory.py sync

func-inventory-check: ## Check the inventory against the build, the documentation and the case matrix (LIVE=1: and a running cluster)
	$(FUNC) inventory-check
endif
