# Changelog

## [0.19.0](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.18.0...v0.19.0) (2026-12-17)


### Features

* require Python 3.11 or newer (&lt;a ([cf2c4a7](https://github.com/meridianlabs-ai/inspect_flow/commit/cf2c4a7b8025e7a482cf80fc2f9a572ed5ad3555))


### Bug Fixes

* refuse a live Model whose aws_* args would be lost in another process ([#1036](https://github.com/meridianlabs-ai/inspect_flow/issues/1036)) ([27d4f37](https://github.com/meridianlabs-ai/inspect_flow/commit/27d4f37eb5d3ae3405ce9ccb920d9236d6441edf))
* scan step rejects a model role without "=" instead of clearing the scan job's roles ([#1044](https://github.com/meridianlabs-ai/inspect_flow/issues/1044)) ([3e07c77](https://github.com/meridianlabs-ai/inspect_flow/commit/3e07c7765be5118a207f871bc0203df2ba2fa0ad))

## [0.18.0](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.17.1...v0.18.0) (2026-12-09)


### Features

* add FlowOptions.tamper_evident_store for inspect-ai 0.3.296 ([#1027](https://github.com/meridianlabs-ai/inspect_flow/issues/1027)) ([3da3cfe](https://github.com/meridianlabs-ai/inspect_flow/commit/3da3cfecef4efc25fbfd296ba3a78db82f30aad2))


### Bug Fixes

* keep FlowModel credentials out of flow.yaml and config output ([#1023](https://github.com/meridianlabs-ai/inspect_flow/issues/1023)) ([6dd10d7](https://github.com/meridianlabs-ai/inspect_flow/commit/6dd10d7b28355e6a3e1b14111a62a448b9309e9f))
* keep model credentials off disk with inspect-ai 0.3.295 ([#1016](https://github.com/meridianlabs-ai/inspect_flow/issues/1016)) ([dedaf92](https://github.com/meridianlabs-ai/inspect_flow/commit/dedaf92d5b7b4fa2eeb1ec0cbf13fc23bfade6f8))
* validate --set overrides that replace a field already set in the spec ([#1010](https://github.com/meridianlabs-ai/inspect_flow/issues/1010)) ([ce27876](https://github.com/meridianlabs-ai/inspect_flow/commit/ce27876d9ebc4aeedd76cb20651dcd7a0079e251))

## [0.17.1](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.17.0...v0.17.1) (2026-12-02)


### Bug Fixes

* accept handle-fed task logs from inspect-ai 0.3.294 ([#1008](https://github.com/meridianlabs-ai/inspect_flow/issues/1008)) ([421eb8a](https://github.com/meridianlabs-ai/inspect_flow/commit/421eb8a1547150fb6b85ccf543481ea208f16cb7))
* convert flow step options annotated int | None or float | None to numbers ([#993](https://github.com/meridianlabs-ai/inspect_flow/issues/993)) ([2e8bd1a](https://github.com/meridianlabs-ai/inspect_flow/commit/2e8bd1abbc8badb459b016ae90115d9e6a56d699))
* do not write scout.yaml when scan is a dry run ([#996](https://github.com/meridianlabs-ai/inspect_flow/issues/996)) ([cf16fc3](https://github.com/meridianlabs-ai/inspect_flow/commit/cf16fc384da1c5341232fb216f455e34020df844))
* keep the trailing slash of a local prefix in flow store remove ([#971](https://github.com/meridianlabs-ai/inspect_flow/issues/971)) ([0fd2d91](https://github.com/meridianlabs-ai/inspect_flow/commit/0fd2d919b2050fffa95efd1837b0bc11562b49ae))
* match copy source_prefix on whole directory components ([#966](https://github.com/meridianlabs-ai/inspect_flow/issues/966)) ([33f909c](https://github.com/meridianlabs-ai/inspect_flow/commit/33f909c1cd56ad797eb2efaf46e89c6fdd2b8557))
* raise NoLogsError when run_step filters an empty log list ([#992](https://github.com/meridianlabs-ai/inspect_flow/issues/992)) ([afc5508](https://github.com/meridianlabs-ai/inspect_flow/commit/afc550892fa07a0def54cda9e4b8105fa68b9b1d))
* recognise an inspect-ai pin on a hashed or commented line in a requirements.txt dependency_file ([#978](https://github.com/meridianlabs-ai/inspect_flow/issues/978)) ([5ed0f95](https://github.com/meridianlabs-ai/inspect_flow/commit/5ed0f95ed881b72c55c52bd3f20397f98742dc94))
* resolve relative bundle_url_mappings keys when only embed_viewer is set ([#979](https://github.com/meridianlabs-ai/inspect_flow/issues/979)) ([1c9829b](https://github.com/meridianlabs-ai/inspect_flow/commit/1c9829b2ddb546b017666b3220e2f67ef3b299f8))
* return no configs from configs_matrix when config is an empty list ([#995](https://github.com/meridianlabs-ai/inspect_flow/issues/995)) ([9eeb8c5](https://github.com/meridianlabs-ai/inspect_flow/commit/9eeb8c5d2a36151a6abfbbe5a8ab7d7d46cc5c75))
* return the eval set result when adding logs to the store fails after the run ([#994](https://github.com/meridianlabs-ai/inspect_flow/issues/994)) ([ea41ebe](https://github.com/meridianlabs-ai/inspect_flow/commit/ea41ebe9ae0cffa7790d4279c6082988d4289d31))
* use the selected sample count as the total in flow list log ([#965](https://github.com/meridianlabs-ai/inspect_flow/issues/965)) ([427f1eb](https://github.com/meridianlabs-ai/inspect_flow/commit/427f1ebcbc47fb2cbebfc8d2733f65519e6817b7))

## [0.17.0](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.16.0...v0.17.0) (2026-11-23)


### Features

* add FlowTask.max_samples for inspect-ai 0.3.292 ([#959](https://github.com/meridianlabs-ai/inspect_flow/issues/959)) ([20cf524](https://github.com/meridianlabs-ai/inspect_flow/commit/20cf524e60fd648ac56f73327cb84c36864d94bb))


### Bug Fixes

* collect INSPECT_EVAL_MODEL provider dependencies for tasks that set only model_roles ([#948](https://github.com/meridianlabs-ai/inspect_flow/issues/948)) ([70c8970](https://github.com/meridianlabs-ai/inspect_flow/commit/70c8970f66c87a0fc54e08711ceed30d399b3a09))
* leave literal braces in spec strings untouched during substitution ([#939](https://github.com/meridianlabs-ai/inspect_flow/issues/939)) ([e49d95a](https://github.com/meridianlabs-ai/inspect_flow/commit/e49d95a5db1a034a235841234dd7b09ef8baf47b))
* only strip the cwd from log_dir and log paths at a path-separator boundary ([#949](https://github.com/meridianlabs-ai/inspect_flow/issues/949)) ([aadfbe0](https://github.com/meridianlabs-ai/inspect_flow/commit/aadfbe0bfa1d0f7eb8457d1163442d6367a016bb))
* resolve relative paths in flow store remove the same way as import ([#954](https://github.com/meridianlabs-ai/inspect_flow/issues/954)) ([7562d57](https://github.com/meridianlabs-ai/inspect_flow/commit/7562d5727205c9268b9328c393bdd69987a6d42b))

## [0.16.0](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.15.0...v0.16.0) (2026-11-16)


### Features

* add FlowOptions.sentinel_proxy for inspect-ai 0.3.290 ([#935](https://github.com/meridianlabs-ai/inspect_flow/issues/935)) ([1e33695](https://github.com/meridianlabs-ai/inspect_flow/commit/1e33695af71be951faae408413cd088cfa17fa87))


### Bug Fixes

* record flow-requirements.txt without building source packages ([#921](https://github.com/meridianlabs-ai/inspect_flow/issues/921)) ([278d685](https://github.com/meridianlabs-ai/inspect_flow/commit/278d685f1ce37be78a32e9c489af32b617b79158))

## [0.15.0](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.14.0...v0.15.0) (2026-11-11)


### ⚠ BREAKING CHANGES

* require Python 3.11 and test on Python 3.14 ([#878](https://github.com/meridianlabs-ai/inspect_flow/issues/878))

### Features

* require Python 3.11 and test on Python 3.14 ([#878](https://github.com/meridianlabs-ai/inspect_flow/issues/878)) ([851ed61](https://github.com/meridianlabs-ai/inspect_flow/commit/851ed6104afe4ffb5e171f25b16b6148c922c0e8))


### Bug Fixes

* honor uv settings and apply a default release cooldown in venv mode ([#905](https://github.com/meridianlabs-ai/inspect_flow/issues/905)) ([28290c3](https://github.com/meridianlabs-ai/inspect_flow/commit/28290c303fa87c1b45810049d4cb800c138fbb0f))

## [0.14.0](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.13.1...v0.14.0) (2026-10-13)


### Features

* reconcile inspect-ai 0.3.278 (add FlowTask.description) and upgrade locked dependencies ([#874](https://github.com/meridianlabs-ai/inspect_flow/issues/874)) ([37cb4a2](https://github.com/meridianlabs-ai/inspect_flow/commit/37cb4a2a632fdda35b139acd29b8b37250f07f60))
* reconcile with inspect-ai 0.3.266 (tool result review policies) ([#842](https://github.com/meridianlabs-ai/inspect_flow/issues/842)) ([9c06625](https://github.com/meridianlabs-ai/inspect_flow/commit/9c06625e9867bf85b61b6ff0dfcd6b07b802642a))


### Bug Fixes

* add meta model provider to auto-dependency table ([#846](https://github.com/meridianlabs-ai/inspect_flow/issues/846)) ([9425b60](https://github.com/meridianlabs-ai/inspect_flow/commit/9425b60601a82933472166bb3db7f8686b420dd1))

## [0.13.1](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.13.0...v0.13.1) (2026-09-19)


### Bug Fixes

* support latest inspect_ai version ([#838](https://github.com/meridianlabs-ai/inspect_flow/issues/838)) ([191eea2](https://github.com/meridianlabs-ai/inspect_flow/commit/191eea2c564561979aa4391600ab26095fc57171))

## [0.13.0](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.12.0...v0.13.0) (2026-09-09)


### ⚠ BREAKING CHANGES

* `FlowModel.default` is removed. A config that declares `default` under a model now fails validation at load; delete the key, it never had any effect. `SpecModelRef.kind` no longer includes `"default"`.

### Features

* add headline_metric and sandbox_prebuilt, reconcile with inspect-ai 0.3.261 ([#804](https://github.com/meridianlabs-ai/inspect_flow/issues/804)) ([3169439](https://github.com/meridianlabs-ai/inspect_flow/commit/3169439eb3e2b81a49159d757a481b59f7d61ce3))
* add incomplete_action/incomplete_max to FlowOptions, reconcile with inspect-ai 0.3.263 ([#817](https://github.com/meridianlabs-ai/inspect_flow/issues/817)) ([4930609](https://github.com/meridianlabs-ai/inspect_flow/commit/4930609b3694e60ddb32a91f33b8f58148d6a2a3))
* support list-valued model roles in FlowTask.model_roles ([#808](https://github.com/meridianlabs-ai/inspect_flow/issues/808)) ([e471403](https://github.com/meridianlabs-ai/inspect_flow/commit/e47140374db14b9e644405b950816b488270741d))


### Bug Fixes

* avoid loading entry points for built-in model providers ([#827](https://github.com/meridianlabs-ai/inspect_flow/issues/827)) ([304c905](https://github.com/meridianlabs-ai/inspect_flow/commit/304c90576d102cc858dd0dfb3b3dae9b2133c143))
* collect venv auto-dependencies from string factory references ([#821](https://github.com/meridianlabs-ai/inspect_flow/issues/821)) ([4f1a8cb](https://github.com/meridianlabs-ai/inspect_flow/commit/4f1a8cb9f977cf9e9a4d596e1f60763e8ec68b03))
* detect venv providers from every declared model reference ([#779](https://github.com/meridianlabs-ai/inspect_flow/issues/779)) ([#809](https://github.com/meridianlabs-ai/inspect_flow/issues/809)) ([9560e61](https://github.com/meridianlabs-ai/inspect_flow/commit/9560e6188606c9fb8c08d61a2efe63f5fada53a9))
* map built-in openai-api, deepseek, sagemaker and other providers to their SDKs ([#819](https://github.com/meridianlabs-ai/inspect_flow/issues/819)) ([#822](https://github.com/meridianlabs-ai/inspect_flow/issues/822)) ([af659dd](https://github.com/meridianlabs-ai/inspect_flow/commit/af659dd0afe6fbb2d1830822f94a1b56e2c3826e))
* remove non-functional FlowModel.default field ([#778](https://github.com/meridianlabs-ai/inspect_flow/issues/778)) ([#810](https://github.com/meridianlabs-ai/inspect_flow/issues/810)) ([1207a4a](https://github.com/meridianlabs-ai/inspect_flow/commit/1207a4a995df661a251df072cf6fac15d923f478))
* resolve model provider dependencies through the inspect-ai registry ([#825](https://github.com/meridianlabs-ai/inspect_flow/issues/825)) ([ac81548](https://github.com/meridianlabs-ai/inspect_flow/commit/ac815482af4e0e5d675512991dbed9c0dc52f42f))

## [0.12.0](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.11.0...v0.12.0) (2026-08-04)


### Features

* public model-reference introspection (iter_model_refs) ([#784](https://github.com/meridianlabs-ai/inspect_flow/issues/784)) ([dc20def](https://github.com/meridianlabs-ai/inspect_flow/commit/dc20def3efd14bea31e51e34c5ce016050070752))
* public validate_portable_spec API ([#785](https://github.com/meridianlabs-ai/inspect_flow/issues/785)) ([64e10bc](https://github.com/meridianlabs-ai/inspect_flow/commit/64e10bc0c43431e99dcd2412f6f7921091a813f1))

## [0.11.0](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.10.0...v0.11.0) (2026-07-22)


### Features

* add turn_limit, score_on_error, checkpoint to FlowTask; widen limit types ([#764](https://github.com/meridianlabs-ai/inspect_flow/issues/764)) ([083da8b](https://github.com/meridianlabs-ai/inspect_flow/commit/083da8b9b9bd2f86fe7d0959e2fd0a31ce545604))
* support inline scanners via scanner on FlowOptions ([#765](https://github.com/meridianlabs-ai/inspect_flow/issues/765)) ([668d268](https://github.com/meridianlabs-ai/inspect_flow/commit/668d2680212b8f539cc5155a6a60db810f87d29e)), closes [#763](https://github.com/meridianlabs-ai/inspect_flow/issues/763)
* support renaming copies in the copy step (suffix and rename params) ([#757](https://github.com/meridianlabs-ai/inspect_flow/issues/757)) ([449ce1d](https://github.com/meridianlabs-ai/inspect_flow/commit/449ce1dc1856fb4b3f63808b30b4b9150360da94))


### Bug Fixes

* reconcile with inspect-ai 0.3.248 (cloudflare provider rename) ([#770](https://github.com/meridianlabs-ai/inspect_flow/issues/770)) ([b636ead](https://github.com/meridianlabs-ai/inspect_flow/commit/b636eadac754acc7924bacb5b98f59118c4e01d1))
* reconcile with inspect-ai 0.3.249 (scout CLI import shim, moonshot provider, regenerated types) ([#773](https://github.com/meridianlabs-ai/inspect_flow/issues/773)) ([a9d5a3b](https://github.com/meridianlabs-ai/inspect_flow/commit/a9d5a3b2373b11d0ea963bc6c32738fa135c9961))
* select the interpreter explicitly when freezing requirements ([#775](https://github.com/meridianlabs-ai/inspect_flow/issues/775)) ([3718697](https://github.com/meridianlabs-ai/inspect_flow/commit/371869798adb2913c720fb184659979b70191c6f))
* upgrade deps and add additional matrix fields ([#750](https://github.com/meridianlabs-ai/inspect_flow/issues/750)) ([20503c0](https://github.com/meridianlabs-ai/inspect_flow/commit/20503c0195520febe83a93ace420bebd9c8b22bf))
* verify FlowTask.version matches loaded task version instead of overwriting ([#760](https://github.com/meridianlabs-ai/inspect_flow/issues/760)) ([15c99b2](https://github.com/meridianlabs-ai/inspect_flow/commit/15c99b2819928f7da83facf22e61a445ec156446))

## [0.10.0](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.9.1...v0.10.0) (2026-07-10)


### Features

* add --json output to read-only CLI commands ([#745](https://github.com/meridianlabs-ai/inspect_flow/issues/745)) ([2981412](https://github.com/meridianlabs-ai/inspect_flow/commit/29814126922cd01e507a57da5ee36f490214decf))
* emit a launch handle file for run discoverability ([#747](https://github.com/meridianlabs-ai/inspect_flow/issues/747)) ([2c0db78](https://github.com/meridianlabs-ai/inspect_flow/commit/2c0db7808cd8cacd34e7b4a7d270352234a282bf))
* signal incomplete runs/checks via exit code and avoid non-TTY hangs ([#744](https://github.com/meridianlabs-ai/inspect_flow/issues/744)) ([6e09d29](https://github.com/meridianlabs-ai/inspect_flow/commit/6e09d29b82bfdfc28f6ada73cf9cb0a4691d7ee3))
* widen --display/DisplayType to Inspect's full set ([#746](https://github.com/meridianlabs-ai/inspect_flow/issues/746)) ([0f71433](https://github.com/meridianlabs-ai/inspect_flow/commit/0f71433c2d99f465f0dfdcb5e84828d62000eb85))


### Bug Fixes

* add hint when eval_set fails due to stale inspect-ai version ([#725](https://github.com/meridianlabs-ai/inspect_flow/issues/725)) ([2160174](https://github.com/meridianlabs-ai/inspect_flow/commit/21601742ec3e1de10960f2a34969de4930d347a5))
* avoid race on flow-requirements.in for concurrent runs in same dir ([#713](https://github.com/meridianlabs-ai/inspect_flow/issues/713)) ([e68e025](https://github.com/meridianlabs-ai/inspect_flow/commit/e68e0258b60db1ba8b5d178f7ad3c0fca0bd08ee))
* let explicit dependencies override auto-detected host pins ([#726](https://github.com/meridianlabs-ai/inspect_flow/issues/726)) ([582b87a](https://github.com/meridianlabs-ai/inspect_flow/commit/582b87a368ff92c697b31b595ebe4ffb8d0749b5))
* return RunResult from public run() ([#742](https://github.com/meridianlabs-ai/inspect_flow/issues/742)) ([b227605](https://github.com/meridianlabs-ai/inspect_flow/commit/b227605aff0ae481d1286bdd39ae73b77f4f46af))


### Documentation

* clarify FlowSpec config grouping and generation-config precedence ([#748](https://github.com/meridianlabs-ai/inspect_flow/issues/748)) ([b9cab48](https://github.com/meridianlabs-ai/inspect_flow/commit/b9cab4816bf9b6f6ae8b8da115374d3a624cdb74))
* expand class-level docstrings for public Flow types ([#716](https://github.com/meridianlabs-ai/inspect_flow/issues/716)) ([b5b0bb0](https://github.com/meridianlabs-ai/inspect_flow/commit/b5b0bb08969e80b160e953761143583d441c232d))

## [0.9.1](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.9.0...v0.9.1) (2026-06-17)


### Bug Fixes

* drive store task-identifier column by TASK_IDENTIFIER_VERSION ([#706](https://github.com/meridianlabs-ai/inspect_flow/issues/706)) ([8173353](https://github.com/meridianlabs-ai/inspect_flow/commit/81733534441802398c103de4ecd19d60116b564d))
* make task-identifier-version-bump test version-agnostic ([#709](https://github.com/meridianlabs-ai/inspect_flow/issues/709)) ([2d2eeb7](https://github.com/meridianlabs-ai/inspect_flow/commit/2d2eeb7c040f636394f29f3988d2931f1b3bbcf1))
* update inspect-ai to 0.3.240 and support new eval_set params ([#704](https://github.com/meridianlabs-ai/inspect_flow/issues/704)) ([eebe5c5](https://github.com/meridianlabs-ai/inspect_flow/commit/eebe5c52fd2763648fa3ba82f5fe8b8206ea8736))


### Documentation

* add InstantiateConfig and after_instantiate to reference ([#698](https://github.com/meridianlabs-ai/inspect_flow/issues/698)) ([17152c9](https://github.com/meridianlabs-ai/inspect_flow/commit/17152c93fd9914f6a0049b28bb48bc804a0169dd))
* correct README to reflect inproc as the default execution mode ([#707](https://github.com/meridianlabs-ai/inspect_flow/issues/707)) ([ede98d4](https://github.com/meridianlabs-ai/inspect_flow/commit/ede98d48d8849c25c5dfccecfa33f32c53f30089))

## [0.9.0](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.8.0...v0.9.0) (2026-05-19)


### Features

* add [@after](https://github.com/after)_instantiate hook ([#695](https://github.com/meridianlabs-ai/inspect_flow/issues/695)) ([69b4c40](https://github.com/meridianlabs-ai/inspect_flow/commit/69b4c407b057d9fab3fa707a2473cdfb9d391e7c))
* add ability to reference python constants in _flow.py form the CLI ([#674](https://github.com/meridianlabs-ai/inspect_flow/issues/674)) ([cff24a3](https://github.com/meridianlabs-ai/inspect_flow/commit/cff24a301d5d4264bd41b70518b1bb4cf02c96bd))
* allow user to pin inspect-ai version via dependencies ([#694](https://github.com/meridianlabs-ai/inspect_flow/issues/694)) ([9a55f74](https://github.com/meridianlabs-ai/inspect_flow/commit/9a55f746509de5f00980ad2684a8c4078cc40bc0))
* flow step scan command ([#680](https://github.com/meridianlabs-ai/inspect_flow/issues/680)) ([941f16e](https://github.com/meridianlabs-ai/inspect_flow/commit/941f16e15a3d0f398a39f8b0661bee39c376e49d))
* parallel task instantiation ([#691](https://github.com/meridianlabs-ai/inspect_flow/issues/691)) ([71f0e51](https://github.com/meridianlabs-ai/inspect_flow/commit/71f0e514a57093431be8f7d15557ae1589adba37))


### Bug Fixes

* `flow store list --display plain` outputs only log paths ([#685](https://github.com/meridianlabs-ai/inspect_flow/issues/685)) ([17d54df](https://github.com/meridianlabs-ai/inspect_flow/commit/17d54dfa5c507851e753e9278216437866e29d92))
* scout.yaml writes paths in a single consistent form ([#686](https://github.com/meridianlabs-ai/inspect_flow/issues/686)) ([#690](https://github.com/meridianlabs-ai/inspect_flow/issues/690)) ([9064884](https://github.com/meridianlabs-ai/inspect_flow/commit/9064884f1c7df888afbf6b0cd704ffa1323d4852))
* switch default display to full and add flow output as a tab ([#681](https://github.com/meridianlabs-ai/inspect_flow/issues/681)) ([282b448](https://github.com/meridianlabs-ai/inspect_flow/commit/282b448910f55f0fb6c3a8a4d7df5a5d37711c24))
* workaround missing pyarrow kernel (and upgrade) ([#696](https://github.com/meridianlabs-ai/inspect_flow/issues/696)) ([799c94e](https://github.com/meridianlabs-ai/inspect_flow/commit/799c94e634789f49245bf0190824b6800903a7f5))


### Documentation

* document @CONST CLI feature ([#679](https://github.com/meridianlabs-ai/inspect_flow/issues/679)) ([2ee155a](https://github.com/meridianlabs-ai/inspect_flow/commit/2ee155a293a64672f2211b9715c02c190b69df14))
* document flow step scan command ([#693](https://github.com/meridianlabs-ai/inspect_flow/issues/693)) ([752f9a2](https://github.com/meridianlabs-ai/inspect_flow/commit/752f9a27797756461e54cc569fdc0067106882ea))

## [0.8.0](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.7.0...v0.8.0) (2026-04-17)


### Features

* flow step command ([#562](https://github.com/meridianlabs-ai/inspect_flow/issues/562)) ([5b0854b](https://github.com/meridianlabs-ai/inspect_flow/commit/5b0854bcf8707452ad949a892caab18a0c196bad))


### Bug Fixes

* add --live option to flow list log ([#630](https://github.com/meridianlabs-ai/inspect_flow/issues/630)) ([b044b6d](https://github.com/meridianlabs-ai/inspect_flow/commit/b044b6d93bdf1d33dbe9283473d94f717cdd003a))
* add --provenance flag to flow list log ([#649](https://github.com/meridianlabs-ai/inspect_flow/issues/649)) ([e0c28bd](https://github.com/meridianlabs-ai/inspect_flow/commit/e0c28bd957016294011f3a302fca518e5c690f9f))
* add --tag filtering support to flow list log ([#626](https://github.com/meridianlabs-ai/inspect_flow/issues/626)) ([908af10](https://github.com/meridianlabs-ai/inspect_flow/commit/908af103673c6822830f73971954324101e7d0e8))
* add numbering to flow list log ([#673](https://github.com/meridianlabs-ai/inspect_flow/issues/673)) ([ec57fd7](https://github.com/meridianlabs-ai/inspect_flow/commit/ec57fd7428698c12a0151009df3b53e7895ab5d4))
* add tags column to task display ([#616](https://github.com/meridianlabs-ai/inspect_flow/issues/616)) ([4f4794d](https://github.com/meridianlabs-ai/inspect_flow/commit/4f4794d3a3449423e3c946a56f9628ac3cf222ce))
* add tags to flow list log ([#629](https://github.com/meridianlabs-ai/inspect_flow/issues/629)) ([04f0f70](https://github.com/meridianlabs-ai/inspect_flow/commit/04f0f702c97ac77432d9206036d076c028f9b618))
* better handling of SSO refresh errors ([#627](https://github.com/meridianlabs-ai/inspect_flow/issues/627)) ([6f6b097](https://github.com/meridianlabs-ai/inspect_flow/commit/6f6b097a51576b3bb228cc84bb9ad1cca50750de))
* consistent --store param ([#636](https://github.com/meridianlabs-ai/inspect_flow/issues/636)) ([158ae48](https://github.com/meridianlabs-ai/inspect_flow/commit/158ae480de43254c30632941c8e6ea246f6936f2))
* flow check command improvements ([#614](https://github.com/meridianlabs-ai/inspect_flow/issues/614)) ([d337fe5](https://github.com/meridianlabs-ai/inspect_flow/commit/d337fe556c71eb72f482b3da522d08cfeba8329d))
* flow list log default to multiline format ([#628](https://github.com/meridianlabs-ai/inspect_flow/issues/628)) ([6cfbab4](https://github.com/meridianlabs-ai/inspect_flow/commit/6cfbab45fef57fdd75ad855a6fa04b37a5462c70))
* improve --set help text ([#622](https://github.com/meridianlabs-ai/inspect_flow/issues/622)) ([8859d5d](https://github.com/meridianlabs-ai/inspect_flow/commit/8859d5d0ed6aa3df1ecddbae41e7540e46b5ac50))
* improve and document filter behavior ([#632](https://github.com/meridianlabs-ai/inspect_flow/issues/632)) ([b069e2f](https://github.com/meridianlabs-ai/inspect_flow/commit/b069e2fc4988a6cd23ff3c738846fa7f251116ea))
* improve handling of KeyboardInterrupt during eval_set ([#607](https://github.com/meridianlabs-ai/inspect_flow/issues/607)) ([ebf3789](https://github.com/meridianlabs-ai/inspect_flow/commit/ebf378951e8b16ae82b2cb42f46355e1695f2e54))
* improve list log performance by reading samples async ([#609](https://github.com/meridianlabs-ai/inspect_flow/issues/609)) ([06f4813](https://github.com/meridianlabs-ai/inspect_flow/commit/06f481344c7e268e8830f93649c22c566a912528))
* improve performance of adding logs to store ([#663](https://github.com/meridianlabs-ai/inspect_flow/issues/663)) ([bb91abc](https://github.com/meridianlabs-ai/inspect_flow/commit/bb91abcff9fd38f30e43e62510ba458626f50f6f))
* improved flow list log output format ([#638](https://github.com/meridianlabs-ai/inspect_flow/issues/638)) ([37b6f3f](https://github.com/meridianlabs-ai/inspect_flow/commit/37b6f3fd7b58207a36886696f85f11de23f0a05a))
* including files with just [@step](https://github.com/step) function ([#623](https://github.com/meridianlabs-ai/inspect_flow/issues/623)) ([922a9d1](https://github.com/meridianlabs-ai/inspect_flow/commit/922a9d1d42b33750f773c1010cfb16ded96314b5))
* installing git+ additional depcencies ([#672](https://github.com/meridianlabs-ai/inspect_flow/issues/672)) ([c0fb27a](https://github.com/meridianlabs-ai/inspect_flow/commit/c0fb27afb204b562610745f31ab77287baa1b9e0))
* move duplicate logs before unnexpected logs in flow check output ([#665](https://github.com/meridianlabs-ai/inspect_flow/issues/665)) ([d9f9f10](https://github.com/meridianlabs-ai/inspect_flow/commit/d9f9f1054ee636b559f35aac1af723cfd170c4f9))
* remove unused _StepDecorator ([#670](https://github.com/meridianlabs-ai/inspect_flow/issues/670)) ([ae3a829](https://github.com/meridianlabs-ai/inspect_flow/commit/ae3a82949e7c762a0d401cc6b8857101d32a8e0c))
* return results from check API method ([#615](https://github.com/meridianlabs-ai/inspect_flow/issues/615)) ([c2f9318](https://github.com/meridianlabs-ai/inspect_flow/commit/c2f93188de388e3e84f91dc6e4b5b7d536a94413))
* steps write new logs to store ([#625](https://github.com/meridianlabs-ai/inspect_flow/issues/625)) ([499ebd6](https://github.com/meridianlabs-ai/inspect_flow/commit/499ebd62e90ad1afc545c68f02ee88f4b14c14ba))
* support factory instantiation in venv mode ([#624](https://github.com/meridianlabs-ai/inspect_flow/issues/624)) ([bc90db4](https://github.com/meridianlabs-ai/inspect_flow/commit/bc90db4bfd39c7272a81176955dffd95c2aca06d))
* task differentiator when FlowFactory args are used ([#647](https://github.com/meridianlabs-ai/inspect_flow/issues/647)) ([90a119c](https://github.com/meridianlabs-ai/inspect_flow/commit/90a119ccc74309e3a8308e14d096441d7cd680fd))
* update display to show summary at bottom of box ([#639](https://github.com/meridianlabs-ai/inspect_flow/issues/639)) ([8124c1b](https://github.com/meridianlabs-ai/inspect_flow/commit/8124c1b4b3ed61546c78583cd8bf1fcd1391133c))


### Documentation

* add documentation for flow steps and flow check ([#667](https://github.com/meridianlabs-ai/inspect_flow/issues/667)) ([2ea1895](https://github.com/meridianlabs-ai/inspect_flow/commit/2ea1895daa148943dcdfb43a502263b50dc9d63a))
* clarify list log falls back to default store when PATH not provided ([#634](https://github.com/meridianlabs-ai/inspect_flow/issues/634)) ([c60f83a](https://github.com/meridianlabs-ai/inspect_flow/commit/c60f83a341b80148a6500edaaa2e329877f671bf))

## [0.7.0](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.6.0...v0.7.0) (2026-03-24)


### Features

* FlowFactory to provide type checking of factory argumnets ([#580](https://github.com/meridianlabs-ai/inspect_flow/issues/580)) ([8403977](https://github.com/meridianlabs-ai/inspect_flow/commit/8403977d82f05bec12ba595e345699708e098ffe))
* list log command ([#575](https://github.com/meridianlabs-ai/inspect_flow/issues/575)) ([87e6b28](https://github.com/meridianlabs-ai/inspect_flow/commit/87e6b2869dadab511d689843b1e5ab6ac754e3b9))
* store_read and store_write flags. Default store_read off. ([#585](https://github.com/meridianlabs-ai/inspect_flow/issues/585)) ([d9f75b6](https://github.com/meridianlabs-ai/inspect_flow/commit/d9f75b6c0e4f6d078a56b4141a344fb2a7c38875))


### Bug Fixes

* add support for tags on FlowTask ([#593](https://github.com/meridianlabs-ai/inspect_flow/issues/593)) ([4d070d7](https://github.com/meridianlabs-ai/inspect_flow/commit/4d070d71ad8c3291571a3cadc78e1432ea6fc422))
* add viewer url column to flow list log ([#586](https://github.com/meridianlabs-ai/inspect_flow/issues/586)) ([c877ecb](https://github.com/meridianlabs-ai/inspect_flow/commit/c877ecb51a36418f128462762020e3e683a24dcc))
* count of samples in log when results is missing or invalidated ([#598](https://github.com/meridianlabs-ai/inspect_flow/issues/598)) ([8bca19e](https://github.com/meridianlabs-ai/inspect_flow/commit/8bca19eeb9bd0b8463bf8bab977155dfe0609a0c))
* do not output file:// prefix in list log tree format ([#581](https://github.com/meridianlabs-ai/inspect_flow/issues/581)) ([3fe7859](https://github.com/meridianlabs-ai/inspect_flow/commit/3fe7859a94cfbdb31c1b005f5ca05f79f41aad64))
* ensure inspect_ai log level is set correctly before calling eval_set ([#576](https://github.com/meridianlabs-ai/inspect_flow/issues/576)) ([78f2923](https://github.com/meridianlabs-ai/inspect_flow/commit/78f292315380358f67ec950e0b1e0c24dd3f93eb))
* improved output for store usage ([#591](https://github.com/meridianlabs-ai/inspect_flow/issues/591)) ([dc38b34](https://github.com/meridianlabs-ai/inspect_flow/commit/dc38b34d0c524d8321c0bbfee882f31364035b20))
* preserve task name when provided ([#563](https://github.com/meridianlabs-ai/inspect_flow/issues/563)) ([a02da20](https://github.com/meridianlabs-ai/inspect_flow/commit/a02da20a5d8b3deebe56b50021717f3202f3f8dd))
* resolve relative paths on import ([#597](https://github.com/meridianlabs-ai/inspect_flow/issues/597)) ([e5d3268](https://github.com/meridianlabs-ai/inspect_flow/commit/e5d32686b5db73e46517cc46abd6be89172bfa38))
* set default display to rich ([#577](https://github.com/meridianlabs-ai/inspect_flow/issues/577)) ([77ad180](https://github.com/meridianlabs-ai/inspect_flow/commit/77ad1804b1601c4cd57f714fd93a67e57d7761e7))
* support multiple --store-filter ([#596](https://github.com/meridianlabs-ai/inspect_flow/issues/596)) ([617c9be](https://github.com/meridianlabs-ai/inspect_flow/commit/617c9be8a3e518811e4897d915720899c6646cdf))
* support multiple log filters ([#592](https://github.com/meridianlabs-ai/inspect_flow/issues/592)) ([1dcdf32](https://github.com/meridianlabs-ai/inspect_flow/commit/1dcdf327d471471745fe22643f0f371a6ad7f03a))
* update to new embedded_viewer path ([#590](https://github.com/meridianlabs-ai/inspect_flow/issues/590)) ([ebfbe8b](https://github.com/meridianlabs-ai/inspect_flow/commit/ebfbe8b31faab1be6c0099c60b853b325648fa75))


### Documentation

* update docs for PRs [#577](https://github.com/meridianlabs-ai/inspect_flow/issues/577), [#575](https://github.com/meridianlabs-ai/inspect_flow/issues/575), [#563](https://github.com/meridianlabs-ai/inspect_flow/issues/563), [#552](https://github.com/meridianlabs-ai/inspect_flow/issues/552), [#551](https://github.com/meridianlabs-ai/inspect_flow/issues/551), [#550](https://github.com/meridianlabs-ai/inspect_flow/issues/550), [#580](https://github.com/meridianlabs-ai/inspect_flow/issues/580) ([#584](https://github.com/meridianlabs-ai/inspect_flow/issues/584)) ([5b0646d](https://github.com/meridianlabs-ai/inspect_flow/commit/5b0646d1bec7beb3143d9dd67a933f8f0c31d666))
* update docs for PRs [#592](https://github.com/meridianlabs-ai/inspect_flow/issues/592), [#593](https://github.com/meridianlabs-ai/inspect_flow/issues/593) ([#595](https://github.com/meridianlabs-ai/inspect_flow/issues/595)) ([a9214cb](https://github.com/meridianlabs-ai/inspect_flow/commit/a9214cb56cb4a161ae0f30c8bd9188f9a3372cf3))
* update docs for store_read/store_write changes ([#585](https://github.com/meridianlabs-ai/inspect_flow/issues/585)) ([#588](https://github.com/meridianlabs-ai/inspect_flow/issues/588)) ([24a173b](https://github.com/meridianlabs-ai/inspect_flow/commit/24a173b849b89498117a829f2af7f64af9c0f367))

## [0.6.0](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.5.0...v0.6.0) (2026-03-16)


### Features

* store filtering ([#552](https://github.com/meridianlabs-ai/inspect_flow/issues/552)) ([e197b1c](https://github.com/meridianlabs-ai/inspect_flow/commit/e197b1cf5262d16849ce77ea555f6ad4df6318f1))


### Bug Fixes

* --copy-from support for s3: paths ([#551](https://github.com/meridianlabs-ai/inspect_flow/issues/551)) ([e1fe49a](https://github.com/meridianlabs-ai/inspect_flow/commit/e1fe49a3f5a84fa4da5ba4161e74f946c557aee8))
* add embed_viewer location to output ([#550](https://github.com/meridianlabs-ai/inspect_flow/issues/550)) ([7a87b43](https://github.com/meridianlabs-ai/inspect_flow/commit/7a87b435bba41661c7bfb22d4503bb0fda49636a))
* add support for embed_viewer option ([#544](https://github.com/meridianlabs-ai/inspect_flow/issues/544)) ([d310ef5](https://github.com/meridianlabs-ai/inspect_flow/commit/d310ef50fb7ab508d326a8786d48e7b7dce5b810))
* improve output when both bundle and embed_viewer are set ([#553](https://github.com/meridianlabs-ai/inspect_flow/issues/553)) ([2b285a9](https://github.com/meridianlabs-ai/inspect_flow/commit/2b285a9ae69c1ded1936973925a939c16d65fa0c))
* print paths using console wrapping so they are copyable ([#554](https://github.com/meridianlabs-ai/inspect_flow/issues/554)) ([2ea750d](https://github.com/meridianlabs-ai/inspect_flow/commit/2ea750deb3e439331c488cc655238d8d3071c463))
* re-set moto env vars before each S3 test ([#543](https://github.com/meridianlabs-ai/inspect_flow/issues/543)) ([216fdeb](https://github.com/meridianlabs-ai/inspect_flow/commit/216fdeb585d6bd6c9a97950129471e3c3be11b33))
* Update dependencies (includes embed_viewer fix) ([#561](https://github.com/meridianlabs-ai/inspect_flow/issues/561)) ([27d4a4b](https://github.com/meridianlabs-ai/inspect_flow/commit/27d4a4b48dbf4532144db1fbd6281c559244d896))
* update inspect and support new fields and limit matrixing ([#538](https://github.com/meridianlabs-ai/inspect_flow/issues/538)) ([553e6c1](https://github.com/meridianlabs-ai/inspect_flow/commit/553e6c1941d631fcd98ff09a21d393626a7002e5))
* upgrade inspect-ai and fix absolute path issue ([#542](https://github.com/meridianlabs-ai/inspect_flow/issues/542)) ([a47cbd3](https://github.com/meridianlabs-ai/inspect_flow/commit/a47cbd3b31cc256da1b50d5f343ad5edb5d992de))


### Documentation

* add documentation for matrix limits, function configs, and YAML support ([#540](https://github.com/meridianlabs-ai/inspect_flow/issues/540)) ([7a2ffc0](https://github.com/meridianlabs-ai/inspect_flow/commit/7a2ffc024aab656a1aba425d9a9fdf173d064440))
* document embed_viewer option in viewer bundling section ([#546](https://github.com/meridianlabs-ai/inspect_flow/issues/546)) ([dd53edd](https://github.com/meridianlabs-ai/inspect_flow/commit/dd53eddbc8060d289f7c754c8b1460eff53870a9))

## [0.5.0](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.4.1...v0.5.0) (2026-03-06)


### Features

* add --resume flag to reuse previous log dir ([#532](https://github.com/meridianlabs-ai/inspect_flow/issues/532)) ([a2d9ea9](https://github.com/meridianlabs-ai/inspect_flow/commit/a2d9ea92c81a75acd227cbe1f95b44822058e539))


### Bug Fixes

* --log-dir-create-unique creates subdir with the current timestamp ([#526](https://github.com/meridianlabs-ai/inspect_flow/issues/526)) ([392e34e](https://github.com/meridianlabs-ai/inspect_flow/commit/392e34e5d69df4f7d47f618cf2806d3a2a43cd85))
* add DATETIME substitution ([#527](https://github.com/meridianlabs-ai/inspect_flow/issues/527)) ([2ad8104](https://github.com/meridianlabs-ai/inspect_flow/commit/2ad81040b70e14dfdba4dbeecea06d4c232b1ce6))
* add task name as context to display on instantiation errors ([#536](https://github.com/meridianlabs-ai/inspect_flow/issues/536)) ([ad14540](https://github.com/meridianlabs-ai/inspect_flow/commit/ad14540772867780b107bbdf01ace6e18ad9c515))
* ensure bundle url ends with a / ([#515](https://github.com/meridianlabs-ai/inspect_flow/issues/515)) ([f04a04a](https://github.com/meridianlabs-ai/inspect_flow/commit/f04a04a3d4219de24f34cfebdc6f1a43810a396c))
* s3 store paths with trailing slash ([#535](https://github.com/meridianlabs-ai/inspect_flow/issues/535)) ([8c6568a](https://github.com/meridianlabs-ai/inspect_flow/commit/8c6568a245e585579e2d2b1568fb7d85497a94b1))
* support reading default model from env var ([#524](https://github.com/meridianlabs-ai/inspect_flow/issues/524)) ([e4eafe9](https://github.com/meridianlabs-ai/inspect_flow/commit/e4eafe959af1f19a924238643a9ded02650c67dc))
* upgrade packages and import TASK_IDENTIFIER_VERSION from inspect ([#513](https://github.com/meridianlabs-ai/inspect_flow/issues/513)) ([5a2f846](https://github.com/meridianlabs-ai/inspect_flow/commit/5a2f8464fd82b366d7b2f7816c9688fe3003788e))
* use absolute URLs for README images so they render on PyPI ([#530](https://github.com/meridianlabs-ai/inspect_flow/issues/530)) ([f6f8f35](https://github.com/meridianlabs-ai/inspect_flow/commit/f6f8f35347f3daa47df31db274c7b1fb4ec8e9ac))


### Documentation

* add llms.txt and llms-full.txt generation ([#517](https://github.com/meridianlabs-ai/inspect_flow/issues/517)) ([959cf28](https://github.com/meridianlabs-ai/inspect_flow/commit/959cf28d40855ec6024b7413113fa23dff29d079))
* improve API reference docs ([#523](https://github.com/meridianlabs-ai/inspect_flow/issues/523)) ([f1fc94f](https://github.com/meridianlabs-ai/inspect_flow/commit/f1fc94f4d4fa3e8277fefc7c017e104a0acb6e0e))
* update docs for --resume, {DATETIME}, and --log-dir-create-unique ([#529](https://github.com/meridianlabs-ai/inspect_flow/issues/529)) ([f32fa5c](https://github.com/meridianlabs-ai/inspect_flow/commit/f32fa5c6540892f2286a893db1b457479185fabf))

## [0.4.1](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.4.0...v0.4.1) (2026-02-20)


### Bug Fixes

* add docstring to DisplayType for quarto docs build ([#504](https://github.com/meridianlabs-ai/inspect_flow/issues/504)) ([dfdf661](https://github.com/meridianlabs-ai/inspect_flow/commit/dfdf661df75c2f3f4c42c9e9fe87c3be47f3939f))
* compile with conflicting git urls ([#508](https://github.com/meridianlabs-ai/inspect_flow/issues/508)) ([b0f3324](https://github.com/meridianlabs-ai/inspect_flow/commit/b0f33243e02462d9d7b222d32cb7a4652b87ea34))
* default to have eval_set use the flow log_level if not explicitly set in FlowOptions ([#507](https://github.com/meridianlabs-ai/inspect_flow/issues/507)) ([8bf12d5](https://github.com/meridianlabs-ai/inspect_flow/commit/8bf12d53a5de2775a7205add3b0d88168a376ad5))
* tests to handle inspect_ai installed from git ([#506](https://github.com/meridianlabs-ai/inspect_flow/issues/506)) ([26b5925](https://github.com/meridianlabs-ai/inspect_flow/commit/26b59254f87c4d28f445235a72288c2978464cd6))

## [0.4.0](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.3.0...v0.4.0) (2026-02-19)


### Features

* flow store to enable log reuse across directories ([#340](https://github.com/meridianlabs-ai/inspect_flow/issues/340)) ([bc5d993](https://github.com/meridianlabs-ai/inspect_flow/commit/bc5d9935c63cef984edcdc0f6ccc6a61ee6ea716))


### Bug Fixes

* add progress console output for loading tasks ([#476](https://github.com/meridianlabs-ai/inspect_flow/issues/476)) ([763023d](https://github.com/meridianlabs-ai/inspect_flow/commit/763023d6d0a3b0b644ee0e6096a592fbb8702a81))
* avoid extra output on Ctrl+C ([#475](https://github.com/meridianlabs-ai/inspect_flow/issues/475)) ([638bdf6](https://github.com/meridianlabs-ai/inspect_flow/commit/638bdf6d8733e9509cfa39bff9488d580adaf5b6))
* display_type set in options ([#473](https://github.com/meridianlabs-ai/inspect_flow/issues/473)) ([0fd9213](https://github.com/meridianlabs-ai/inspect_flow/commit/0fd92133e2f1e2f2615fc2eef3fa138e3c91be63))

## [0.3.0](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.2.2...v0.3.0) (2026-02-03)


### Features

* improved console output ([#466](https://github.com/meridianlabs-ai/inspect_flow/issues/466)) ([247725f](https://github.com/meridianlabs-ai/inspect_flow/commit/247725fd141182b20b568733c6bf7f1c71e841f9))


### Bug Fixes

* _flow.py should not include itself when loaded directly ([#467](https://github.com/meridianlabs-ai/inspect_flow/issues/467)) ([3e26333](https://github.com/meridianlabs-ai/inspect_flow/commit/3e2633372f1950b0c6f86ae0f4de51843d293f18)), closes [#465](https://github.com/meridianlabs-ai/inspect_flow/issues/465)
* log-dir-create-unique corrected handling of paths ending in / ([#451](https://github.com/meridianlabs-ai/inspect_flow/issues/451)) ([2f5b3ab](https://github.com/meridianlabs-ai/inspect_flow/commit/2f5b3ab9744d86a9a697d65de29391f69dba43a3))
* test bundle_dir location and stricter type checking ([#463](https://github.com/meridianlabs-ai/inspect_flow/issues/463)) ([11f2328](https://github.com/meridianlabs-ai/inspect_flow/commit/11f232806c1a3292433f8401918d4865ad5357fc))
* use rich display of exception traceback ([#459](https://github.com/meridianlabs-ai/inspect_flow/issues/459)) ([70d0ff7](https://github.com/meridianlabs-ai/inspect_flow/commit/70d0ff743b4820e25ed2b9a77d8aa72d2a4de8db))

## [0.2.2](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.2.1...v0.2.2) (2026-01-26)


### Bug Fixes

* remove duplicated inspect_ai code ([#444](https://github.com/meridianlabs-ai/inspect_flow/issues/444)) ([c6c141c](https://github.com/meridianlabs-ai/inspect_flow/commit/c6c141cad42f997a2b128add00688e9c4a2024ec))
* use inspect-ai load_tasks to ensure task path is captured correctly ([#441](https://github.com/meridianlabs-ai/inspect_flow/issues/441)) ([b34e303](https://github.com/meridianlabs-ai/inspect_flow/commit/b34e303c7e504402c894ffc8b92539d18e94914a))

## [0.2.1](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.2.0...v0.2.1) (2026-01-23)


### Bug Fixes

* apply substitutions, defaults, and call [@after](https://github.com/after)_load functions after overrides ([#440](https://github.com/meridianlabs-ai/inspect_flow/issues/440)) ([0b507c9](https://github.com/meridianlabs-ai/inspect_flow/commit/0b507c96d26adf713636b7484535c9fe476e57c6))
* enable relative imports for local file ([#436](https://github.com/meridianlabs-ai/inspect_flow/issues/436)) ([50d8a43](https://github.com/meridianlabs-ai/inspect_flow/commit/50d8a43920c9d7c5c66e7da5a99841ee73b1798e))
* RuntimeError when calling run while loading a spec file ([#434](https://github.com/meridianlabs-ai/inspect_flow/issues/434)) ([411aa08](https://github.com/meridianlabs-ai/inspect_flow/commit/411aa08ac5ff52573501c61d2ff794bd7c78b1db))


### Documentation

* document extra_args for per-task customization ([#439](https://github.com/meridianlabs-ai/inspect_flow/issues/439)) ([8210b3a](https://github.com/meridianlabs-ai/inspect_flow/commit/8210b3a6dcfed85d282937304e37a25afc04d722))

## [0.2.0](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.1.4...v0.2.0) (2026-01-22)


### Features

* default to running inproc and support for inspect-ai types ([#421](https://github.com/meridianlabs-ai/inspect_flow/issues/421)) ([0ad7ff1](https://github.com/meridianlabs-ai/inspect_flow/commit/0ad7ff1))
* support specifying tools for a FlowTask ([#401](https://github.com/meridianlabs-ai/inspect_flow/issues/401)) ([3a5903a](https://github.com/meridianlabs-ai/inspect_flow/commit/3a5903a3077c4850c5664976ee4615b7a6935a4c))


### Bug Fixes

* add --log-dir-allow-dirty flag ([#416](https://github.com/meridianlabs-ai/inspect_flow/issues/416)) ([a27f79d](https://github.com/meridianlabs-ai/inspect_flow/commit/a27f79d936b62996a8936890104d3e93306e5815))
* Allow including flow spec objects ([#420](https://github.com/meridianlabs-ai/inspect_flow/issues/420)) ([52dade6](https://github.com/meridianlabs-ai/inspect_flow/commit/52dade680a09d2df7f3b8905770e3b21aa9bcbe2))
* auto collect dependencies from INSPECT_EVAL_MODEL ([#415](https://github.com/meridianlabs-ai/inspect_flow/issues/415)) ([cba3f4d](https://github.com/meridianlabs-ai/inspect_flow/commit/cba3f4d2519dad62cf2833d1fb5af14301ba89a2))
* Deduplicate pip freeze output ([#422](https://github.com/meridianlabs-ai/inspect_flow/issues/422)) ([a2fa987](https://github.com/meridianlabs-ai/inspect_flow/commit/a2fa987eca2ea31b8385ea92fe0cb2922b5dfc31))
* handle non-Sequence input in matrix arguments ([#414](https://github.com/meridianlabs-ai/inspect_flow/issues/414)) ([bf46b9c](https://github.com/meridianlabs-ai/inspect_flow/commit/bf46b9c625abbd231ea9d86377948d18a4feab23))
* update test to not modify uv.lock ([#409](https://github.com/meridianlabs-ai/inspect_flow/issues/409)) ([a9ab22c](https://github.com/meridianlabs-ai/inspect_flow/commit/a9ab22c5e2d14523779d45eae82fc08c31e525c6))


### Documentation

* inproc execution mode updates ([#433](https://github.com/meridianlabs-ai/inspect_flow/issues/433)) ([8c56f9f](https://github.com/meridianlabs-ai/inspect_flow/commit/8c56f9f9790957a01a0188927634f67fb83a40f3))
* update defaults.qmd for FlowSpec includes ([#425](https://github.com/meridianlabs-ai/inspect_flow/issues/425)) ([c979e0b](https://github.com/meridianlabs-ai/inspect_flow/commit/c979e0bd6072f4c85fb49b56e719b6eb5dc25fdc))

## [0.1.4](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.1.3...v0.1.4) (2026-01-14)


### Bug Fixes

* add hashes to flow-requirements.txt ([#381](https://github.com/meridianlabs-ai/inspect_flow/issues/381)) ([e870d79](https://github.com/meridianlabs-ai/inspect_flow/commit/e870d7904bcc886d4a3811c79a74abe29f0e2559))
* correctly write flow-requirements.txt to s3 ([#375](https://github.com/meridianlabs-ai/inspect_flow/issues/375)) ([abaecd4](https://github.com/meridianlabs-ai/inspect_flow/commit/abaecd493a962717e7177a9462d6b9a434df429c))
* improved str representation of flow_types ([#382](https://github.com/meridianlabs-ai/inspect_flow/issues/382)) ([eb04076](https://github.com/meridianlabs-ai/inspect_flow/commit/eb0407627c5d2fe08f7e339dbc84e5bfa61903d8))

## [0.1.3](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.1.2...v0.1.3) (2026-01-06)


### Bug Fixes

* ensure logging works in run process in venv ([#343](https://github.com/meridianlabs-ai/inspect_flow/issues/343)) ([530eb8e](https://github.com/meridianlabs-ai/inspect_flow/commit/530eb8e5902ef3212bd12f63e22980a34e812b8e))
* improved errors on duplicate tasks ([#353](https://github.com/meridianlabs-ai/inspect_flow/issues/353)) ([21fd03c](https://github.com/meridianlabs-ai/inspect_flow/commit/21fd03cf58432b793bffbe627a1e688143decad2))
* remove unneeded generated types (and package upgrade) ([#349](https://github.com/meridianlabs-ai/inspect_flow/issues/349)) ([844ab79](https://github.com/meridianlabs-ai/inspect_flow/commit/844ab79812ecd9b324c2c213c5ca50b9318823a6))
* support s3 paths on CLI ([#339](https://github.com/meridianlabs-ai/inspect_flow/issues/339)) ([b63f483](https://github.com/meridianlabs-ai/inspect_flow/commit/b63f4839593ebeb821b0b14d451a8864365c5ab3))
* use python version specified in uv.lock file ([#352](https://github.com/meridianlabs-ai/inspect_flow/issues/352)) ([291a89b](https://github.com/meridianlabs-ai/inspect_flow/commit/291a89b5c0ed446bd3f142d18924a2f149090cdb))

## [0.1.2](https://github.com/meridianlabs-ai/inspect_flow/compare/v0.1.1...v0.1.2) (2025-12-15)


### Bug Fixes

* add logging of include files ([#330](https://github.com/meridianlabs-ai/inspect_flow/issues/330)) ([29f6c8c](https://github.com/meridianlabs-ai/inspect_flow/commit/29f6c8c6e443a158069471573643f209b7db26b6))
* add uv_sync_args to dependency configuration ([#328](https://github.com/meridianlabs-ai/inspect_flow/issues/328)) ([89dfd51](https://github.com/meridianlabs-ai/inspect_flow/commit/89dfd51118f84b0eb46249701e4f709aa0c8dfe6))
* Do not write flow-requirements.txt if dry_run ([#335](https://github.com/meridianlabs-ai/inspect_flow/issues/335)) ([fd1d42a](https://github.com/meridianlabs-ai/inspect_flow/commit/fd1d42a16a482e90089d0af45a2dca6868dc98de))
* maintain package version for installed packages in venv ([#332](https://github.com/meridianlabs-ai/inspect_flow/issues/332)) ([a7564db](https://github.com/meridianlabs-ai/inspect_flow/commit/a7564db0f93ded2dcee86083601c2bc62521e05a))
* warning when multiple dependency files found ([#337](https://github.com/meridianlabs-ai/inspect_flow/issues/337)) ([3fa1239](https://github.com/meridianlabs-ai/inspect_flow/commit/3fa123944bcaf225eafaed7e74f63ad637e989a8))

## [0.1.1](https://github.com/meridianlabs-ai/inspect_flow/compare/0.1.0...v0.1.1) (2025-12-11)


### Bug Fixes

* Rename FlowJob to FlowSpec
* Fix log paths in Inspect output
* Rename bundle_url_map to bundle_url_mappings
* Apply defaults when loading FlowSpec


### Documentation

* Add CHANGELOG.md ([#322](https://github.com/meridianlabs-ai/inspect_flow/issues/322)) ([0f5a294](https://github.com/meridianlabs-ai/inspect_flow/commit/0f5a29464b144ca34927eb393d03e56e8ccd780b))

## [0.1.0](https://github.com/meridianlabs-ai/inspect_flow/releases/tag/0.1.0) (2025-12-05)

### Features
* Flow support for configuration repeatability and sharing
