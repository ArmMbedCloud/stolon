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
endif
