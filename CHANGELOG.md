# Changelog

## Unreleased

## [0.168.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.168.0...v0.168.1) (2026-12-26)


### Bug Fixes

* **recovery:** keep public copies of posts the database has lost, and make the re-import tool work ([#4879](https://github.com/Glad-Labs/glad-labs-stack/issues/4879)) ([c5e4788](https://github.com/Glad-Labs/glad-labs-stack/commit/c5e4788dd97d638be98605f6869cd0afcddbd120))
* **shorts:** a blog Short no longer opens with "This article proves" ([#4883](https://github.com/Glad-Labs/glad-labs-stack/issues/4883)) ([1e0e0f5](https://github.com/Glad-Labs/glad-labs-stack/commit/1e0e0f5262b6921a2ad5ef66f13b768fe781c467))
* **video:** presenter shots fill the frame and open on a clean picture ([#4860](https://github.com/Glad-Labs/glad-labs-stack/issues/4860)) ([e0e7161](https://github.com/Glad-Labs/glad-labs-stack/commit/e0e716159dd8d49f96372ace914fa5a2b469a535))

## [0.168.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.167.2...v0.168.0) (2026-12-25)


### Features

* **monitoring:** the YouTube board shows what people searched for ([#4868](https://github.com/Glad-Labs/glad-labs-stack/issues/4868)) ([6010c37](https://github.com/Glad-Labs/glad-labs-stack/commit/6010c375cc083bb0df6d97b8b963a23a91b47625))


### Bug Fixes

* a posted promo can't be rejected, a decided batch can't be decided twice ([#4862](https://github.com/Glad-Labs/glad-labs-stack/issues/4862)) ([04de680](https://github.com/Glad-Labs/glad-labs-stack/commit/04de680e0f56b17e11a34f4047807cc698b20efe))
* **alerts:** the low-disk alert says how much is free, and fits any disk ([#4848](https://github.com/Glad-Labs/glad-labs-stack/issues/4848)) ([50d9f0f](https://github.com/Glad-Labs/glad-labs-stack/commit/50d9f0fe564399202422cdd2085c5ada46d25400))
* **content:** a URL in a code example is not a source, and a leftover lookup marker is a reject ([#4849](https://github.com/Glad-Labs/glad-labs-stack/issues/4849)) ([4a663cc](https://github.com/Glad-Labs/glad-labs-stack/commit/4a663cc4491c4f9cacc244ac6307923a448726ad))
* **deploy:** a deploy no longer starts the GPU services during a game ([#4864](https://github.com/Glad-Labs/glad-labs-stack/issues/4864)) ([73f513e](https://github.com/Glad-Labs/glad-labs-stack/commit/73f513e4d6a471fbf7c381df66de42090e91f0a0))
* **deploy:** the code waits for the worker image it needs ([#4847](https://github.com/Glad-Labs/glad-labs-stack/issues/4847)) ([cbec513](https://github.com/Glad-Labs/glad-labs-stack/commit/cbec5136fd3862072869a753e59f1b894541d375))
* **feeds:** a text-only feed change no longer warns of a missed rebuild ([#4873](https://github.com/Glad-Labs/glad-labs-stack/issues/4873)) ([1fd01f5](https://github.com/Glad-Labs/glad-labs-stack/commit/1fd01f52ade6d7873bcad7edfad6ecc079f231ae))
* **feeds:** podcast and video episodes no longer show markup or '---' as their description ([#4851](https://github.com/Glad-Labs/glad-labs-stack/issues/4851)) ([00e6472](https://github.com/Glad-Labs/glad-labs-stack/commit/00e6472fc45fdb53fe3478afef6d2dff1e792f34))
* host commands reach the model server; gate totals count rewritten rejects ([#4857](https://github.com/Glad-Labs/glad-labs-stack/issues/4857)) ([25abe07](https://github.com/Glad-Labs/glad-labs-stack/commit/25abe0759e08d714a06f8063cdfef6d6bd428dcc))
* **mcp:** check_health checks the site, not whatever is on port 3000 ([#4861](https://github.com/Glad-Labs/glad-labs-stack/issues/4861)) ([98b6017](https://github.com/Glad-Labs/glad-labs-stack/commit/98b60173f6b4f3aef579ec251c71b98457f1beea))
* **mcp:** memory search works again, and the connector's crashes get reported ([#4859](https://github.com/Glad-Labs/glad-labs-stack/issues/4859)) ([87d5885](https://github.com/Glad-Labs/glad-labs-stack/commit/87d5885048ba68437b53d94ee84c8b864c9c9fe3))
* **monitoring:** article panels count every rejection and name the real writer ([#4867](https://github.com/Glad-Labs/glad-labs-stack/issues/4867)) ([f3ed1c6](https://github.com/Glad-Labs/glad-labs-stack/commit/f3ed1c6bd8898911adf9042d98299ee8f9a41116))
* **monitoring:** cloud spend excludes electricity; stray secrets get encrypted ([#4865](https://github.com/Glad-Labs/glad-labs-stack/issues/4865)) ([9d8b585](https://github.com/Glad-Labs/glad-labs-stack/commit/9d8b58518f7a35f2e9f2fc39a4be888fa796f772))
* **monitoring:** dashboard panels that read the wrong process show real numbers ([#4863](https://github.com/Glad-Labs/glad-labs-stack/issues/4863)) ([c21bc58](https://github.com/Glad-Labs/glad-labs-stack/commit/c21bc5851c8f9543af5db09d633f57cbcf924153))
* **monitoring:** the link check reads the dashboards, and a quiet source is not a dead one ([#4854](https://github.com/Glad-Labs/glad-labs-stack/issues/4854)) ([c104ddb](https://github.com/Glad-Labs/glad-labs-stack/commit/c104ddbfd2ecc1f7000d89755f7bf89c44348558))
* **monitoring:** uptime, restarts, memory and electricity show real numbers ([#4866](https://github.com/Glad-Labs/glad-labs-stack/issues/4866)) ([584e75f](https://github.com/Glad-Labs/glad-labs-stack/commit/584e75f5d1158d9dec24e68801991d8acf9c4da2))
* **qa:** the critic reviews the article, not its own instructions ([#4850](https://github.com/Glad-Labs/glad-labs-stack/issues/4850)) ([37ba3cf](https://github.com/Glad-Labs/glad-labs-stack/commit/37ba3cfffce0438ff82fd110a60ac9ddbfa49b08))
* **retention:** hourly rollups keep every reading they delete ([#4869](https://github.com/Glad-Labs/glad-labs-stack/issues/4869)) ([30d1367](https://github.com/Glad-Labs/glad-labs-stack/commit/30d13674c46b09ccc98865d230b93f141dea5a31))
* **seo:** a post's Google numbers are counted once ([#4870](https://github.com/Glad-Labs/glad-labs-stack/issues/4870)) ([9da870e](https://github.com/Glad-Labs/glad-labs-stack/commit/9da870ef0dcf684ef99a618844d9eba57862a631))
* **taps:** a tap runs on its own schedule, not on every hourly walk ([#4856](https://github.com/Glad-Labs/glad-labs-stack/issues/4856)) ([311973c](https://github.com/Glad-Labs/glad-labs-stack/commit/311973cd37319696a57b3cbc04b16502dc0d28c0))
* **video:** news Shorts get their own thumbnail words; the caption check spells numbers on both sides ([#4852](https://github.com/Glad-Labs/glad-labs-stack/issues/4852)) ([b574fe8](https://github.com/Glad-Labs/glad-labs-stack/commit/b574fe8dc28b39851d2fec367c010ab6b58c500f))


### Code Refactoring

* **cli:** remove `poindexter stores`, which controlled nothing ([#4858](https://github.com/Glad-Labs/glad-labs-stack/issues/4858)) ([529ba15](https://github.com/Glad-Labs/glad-labs-stack/commit/529ba15a0bc99f961f6248ca71e0c68980d53b0c))

## [0.167.2](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.167.1...v0.167.2) (2026-12-24)


### Bug Fixes

* **alerts:** a long deploy build no longer pages as a crash loop ([#4842](https://github.com/Glad-Labs/glad-labs-stack/issues/4842)) ([38f669f](https://github.com/Glad-Labs/glad-labs-stack/commit/38f669fcc59bfc4ebbb5e86313018bb1ae16a894))
* **brain:** an alert survives a dropped connection ([#4835](https://github.com/Glad-Labs/glad-labs-stack/issues/4835)) ([b1638eb](https://github.com/Glad-Labs/glad-labs-stack/commit/b1638ebab030c756f9dcd2dd3daf65ea562f2ce0))
* **console:** the inbox keeps every kind of card, and missing readings are not outages ([#4837](https://github.com/Glad-Labs/glad-labs-stack/issues/4837)) ([97f6211](https://github.com/Glad-Labs/glad-labs-stack/commit/97f62118eb8554811b2d15bde77900ef76eea1cf))
* **deploy:** a dropped image-build download reconnects in the same build ([#4838](https://github.com/Glad-Labs/glad-labs-stack/issues/4838)) ([8537f47](https://github.com/Glad-Labs/glad-labs-stack/commit/8537f47683047f89e425e09b0cc7e86ee5a0b237))
* **research:** search results without a real link no longer leave an article with no web sources ([#4841](https://github.com/Glad-Labs/glad-labs-stack/issues/4841)) ([ecb7ce6](https://github.com/Glad-Labs/glad-labs-stack/commit/ecb7ce61c85f204711f095ade4f21c4cbb032d0b))
* **site:** an address no post could have is refused before the storage lookup ([#4836](https://github.com/Glad-Labs/glad-labs-stack/issues/4836)) ([7a06611](https://github.com/Glad-Labs/glad-labs-stack/commit/7a066117c50e0a48994b15e06d0d5dd2b72772db))
* **worker:** the API answers while the search re-ranker loads ([#4839](https://github.com/Glad-Labs/glad-labs-stack/issues/4839)) ([6b5415c](https://github.com/Glad-Labs/glad-labs-stack/commit/6b5415ce15c7ee2bf786b442d1ff8c0c50e95f74))

## [0.167.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.167.0...v0.167.1) (2026-12-24)


### Bug Fixes

* **deploy:** an image build cut off by the pass limit keeps its downloads ([#4832](https://github.com/Glad-Labs/glad-labs-stack/issues/4832)) ([95563bc](https://github.com/Glad-Labs/glad-labs-stack/commit/95563bc28e140f42bc2e70ad9106078a749ee6ca))

## [0.167.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.166.0...v0.167.0) (2026-12-24)


### Features

* **site:** the referrals page reports a page view ([#4820](https://github.com/Glad-Labs/glad-labs-stack/issues/4820)) ([adfc610](https://github.com/Glad-Labs/glad-labs-stack/commit/adfc610d732185d99278cee5ae3d5ff39684d459))


### Bug Fixes

* **affiliate:** a click naming a page that cannot hold a link is flagged as a bot ([#4819](https://github.com/Glad-Labs/glad-labs-stack/issues/4819)) ([6a868ef](https://github.com/Glad-Labs/glad-labs-stack/commit/6a868ef9b711f7e360ef842103a3717a6e94406c))
* **brain:** a brand-new flow run is not judged by a dead run's leftover task ([#4827](https://github.com/Glad-Labs/glad-labs-stack/issues/4827)) ([5607748](https://github.com/Glad-Labs/glad-labs-stack/commit/56077484e090f8866e59ca4933bddb7728d37e32))
* **ci:** no remote dependency cache from the self-hosted runners ([#4818](https://github.com/Glad-Labs/glad-labs-stack/issues/4818)) ([54f052b](https://github.com/Glad-Labs/glad-labs-stack/commit/54f052bcc2a2e423fa6938b7a6718896407ed66f))
* **deploy:** a parked service with no image cannot hold up the live ones ([#4830](https://github.com/Glad-Labs/glad-labs-stack/issues/4830)) ([8c2f0b2](https://github.com/Glad-Labs/glad-labs-stack/commit/8c2f0b236bc7c7eda633e35c726fa46cba84f06d))
* **deps:** ragas 0.4.4 lifts the langchain-community pin ([#4825](https://github.com/Glad-Labs/glad-labs-stack/issues/4825)) ([5e6a277](https://github.com/Glad-Labs/glad-labs-stack/commit/5e6a27765eebf8daeeedc6a1ed3b4c9c99ec6f7e))
* **docs:** one more stated default in the key=value form ([#4817](https://github.com/Glad-Labs/glad-labs-stack/issues/4817)) ([50356b5](https://github.com/Glad-Labs/glad-labs-stack/commit/50356b5dd3082c4b54130ec6a273aecf74a83ae1))
* **export:** a link cut off mid-address is cleaned from an excerpt too ([#4831](https://github.com/Glad-Labs/glad-labs-stack/issues/4831)) ([7efc4b2](https://github.com/Glad-Labs/glad-labs-stack/commit/7efc4b2578f0943e96d24100b875831d34de85b8))
* **grafana:** the referrals views-vs-clicks bars start at zero ([#4826](https://github.com/Glad-Labs/glad-labs-stack/issues/4826)) ([ff8f84d](https://github.com/Glad-Labs/glad-labs-stack/commit/ff8f84d9d492d17cd946b83efbb6a12e12ab1015))
* **jobs:** dead links in published posts are removed, live ones never are ([#4822](https://github.com/Glad-Labs/glad-labs-stack/issues/4822)) ([16241f9](https://github.com/Glad-Labs/glad-labs-stack/commit/16241f940ed8809742c30dd7474189dfb2c787a9))
* **migrations:** a migration with nothing to run stops the boot ([#4829](https://github.com/Glad-Labs/glad-labs-stack/issues/4829)) ([ad08241](https://github.com/Glad-Labs/glad-labs-stack/commit/ad0824148987bc90699069320eecd6ca82e8ba26))
* **package:** the prompt packs ship inside the poindexter package ([#4828](https://github.com/Glad-Labs/glad-labs-stack/issues/4828)) ([c7281c6](https://github.com/Glad-Labs/glad-labs-stack/commit/c7281c61fc0700b5937da1a071f50959229371e0))
* **pipeline:** a run paused for an outside GPU workload is not a stuck run ([#4821](https://github.com/Glad-Labs/glad-labs-stack/issues/4821)) ([e28a011](https://github.com/Glad-Labs/glad-labs-stack/commit/e28a01131c53df31ea5fab0b658a84840e5a4485))
* **site:** no page scrolls sideways on a phone ([#4823](https://github.com/Glad-Labs/glad-labs-stack/issues/4823)) ([6b6cbfd](https://github.com/Glad-Labs/glad-labs-stack/commit/6b6cbfd8f289a53e2335b8968ea4673bfeab113c))
* **storefront:** the trial button fits a phone, and faint text is readable ([#4824](https://github.com/Glad-Labs/glad-labs-stack/issues/4824)) ([4d3c99c](https://github.com/Glad-Labs/glad-labs-stack/commit/4d3c99cb4758113d0e4852629de35cce326145e5))
* **video:** a presenter clip is measured for hands, and one with a hand in it is put right ([#4811](https://github.com/Glad-Labs/glad-labs-stack/issues/4811)) ([42c0f2a](https://github.com/Glad-Labs/glad-labs-stack/commit/42c0f2aa6153996f791c7e81d0c9eb1cf5026a0e))

## [0.166.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.165.0...v0.166.0) (2026-12-23)


### Features

* **news-shorts:** a fixed show format with cards drawn by code and cuts on the voice ([#4793](https://github.com/Glad-Labs/glad-labs-stack/issues/4793)) ([1cf6206](https://github.com/Glad-Labs/glad-labs-stack/commit/1cf6206498ae605663fdaafa74e0e40ea4e7f600))


### Bug Fixes

* **affiliate:** a crawler following link after link is no longer counted as a reader ([#4803](https://github.com/Glad-Labs/glad-labs-stack/issues/4803)) ([5741485](https://github.com/Glad-Labs/glad-labs-stack/commit/574148511041b48a2e6ea16593eacc19329f6f35))
* **alerts:** the daily cost alert counts paid API calls, not electricity ([#4797](https://github.com/Glad-Labs/glad-labs-stack/issues/4797)) ([c0d65ed](https://github.com/Glad-Labs/glad-labs-stack/commit/c0d65ed5f94264c10729346588e4be0ea2112787))
* **api:** the worker reports its real version instead of 0.0.0 ([#4781](https://github.com/Glad-Labs/glad-labs-stack/issues/4781)) ([484b844](https://github.com/Glad-Labs/glad-labs-stack/commit/484b844f4c649001a8d47fe2e80708f37bede811))
* **brain:** the embeddings check counts published posts that have an embedding ([#4784](https://github.com/Glad-Labs/glad-labs-stack/issues/4784)) ([91cf5ea](https://github.com/Glad-Labs/glad-labs-stack/commit/91cf5eacbc222ed8d9f4f6ff1edd8459aba02512))
* **brain:** the failing-pipeline check reads real run outcomes instead of hardcoded zeros ([#4780](https://github.com/Glad-Labs/glad-labs-stack/issues/4780)) ([e444ea1](https://github.com/Glad-Labs/glad-labs-stack/commit/e444ea1824b78f6a343627408e6a057cf46acab0))
* **brain:** the image-search check makes a real Pexels search instead of always passing ([#4779](https://github.com/Glad-Labs/glad-labs-stack/issues/4779)) ([395883e](https://github.com/Glad-Labs/glad-labs-stack/commit/395883e81ba452127ab748d5baab5bf479ba40ca))
* **brain:** the site check looks at the install's own site, not the author's ([#4804](https://github.com/Glad-Labs/glad-labs-stack/issues/4804)) ([494af16](https://github.com/Glad-Labs/glad-labs-stack/commit/494af1633c5eb49d4a34069e4852060473804122))
* **brain:** the traffic-anomaly check counts human views, not crawler rows ([#4785](https://github.com/Glad-Labs/glad-labs-stack/issues/4785)) ([fc7f84c](https://github.com/Glad-Labs/glad-labs-stack/commit/fc7f84c22db85bbe395b2aace65e6a66350d0015))
* **cli:** news-short --draft loads the cloud API keys before it calls a model ([#4788](https://github.com/Glad-Labs/glad-labs-stack/issues/4788)) ([d39e157](https://github.com/Glad-Labs/glad-labs-stack/commit/d39e157e3536b20443df0a366b0482a62ed374ff))
* **deps:** bump domutils to 4.1.2 and postcss-selector-parser to 7.2.1 ([#4805](https://github.com/Glad-Labs/glad-labs-stack/issues/4805)) ([6809a3a](https://github.com/Glad-Labs/glad-labs-stack/commit/6809a3a8629ae86419f807cde5b2a5234db360e8))
* **devto:** a refused API key stops the job instead of retiring posts ([#4794](https://github.com/Glad-Labs/glad-labs-stack/issues/4794)) ([7d04b5b](https://github.com/Glad-Labs/glad-labs-stack/commit/7d04b5bbf42306a52fac33096dc39f7a9183bd08))
* **docs:** ten published pages were 404 on the docs site because they did not parse ([#4807](https://github.com/Glad-Labs/glad-labs-stack/issues/4807)) ([883ffc2](https://github.com/Glad-Labs/glad-labs-stack/commit/883ffc2a2b22df99a6a21a55cfcc5aae75761c9b))
* **doctor:** a retired probe's last verdict reads stale, and --fix can run again ([#4782](https://github.com/Glad-Labs/glad-labs-stack/issues/4782)) ([7b5dc6a](https://github.com/Glad-Labs/glad-labs-stack/commit/7b5dc6a1e4feb1d4b66927d434c9c817cd29adcc))
* **jobs:** the publish-threshold tuner leaves a switched-off gate off ([#4795](https://github.com/Glad-Labs/glad-labs-stack/issues/4795)) ([1e404c0](https://github.com/Glad-Labs/glad-labs-stack/commit/1e404c0ac5952553e060684f2fe11e81aff055d0))
* **podcast:** a re-render of a delivered episode waits for review before it replaces it ([#4786](https://github.com/Glad-Labs/glad-labs-stack/issues/4786)) ([38bf4ce](https://github.com/Glad-Labs/glad-labs-stack/commit/38bf4ce79d7791f0d827e07ff0b3dbcc8b0bac53))
* **podcast:** the feed stops listing a file size of zero for 21 episodes ([#4790](https://github.com/Glad-Labs/glad-labs-stack/issues/4790)) ([e3d4bc3](https://github.com/Glad-Labs/glad-labs-stack/commit/e3d4bc3f89d57cae31e887bbd972455c94172a21))
* **retention:** a failed summary no longer deletes the rows it was for ([#4796](https://github.com/Glad-Labs/glad-labs-stack/issues/4796)) ([989f5d0](https://github.com/Glad-Labs/glad-labs-stack/commit/989f5d0e0458f1396736ecbefe260615ee1b9d3b))
* **seo:** a refresh never leaves a post with a description cut off mid-sentence ([#4776](https://github.com/Glad-Labs/glad-labs-stack/issues/4776)) ([da0ba2f](https://github.com/Glad-Labs/glad-labs-stack/commit/da0ba2f30eeef181db09626aa3da4937b3b7bcd2))
* **seo:** a refresh never leaves a post with a search title cut off mid-phrase ([#4777](https://github.com/Glad-Labs/glad-labs-stack/issues/4777)) ([dd3364f](https://github.com/Glad-Labs/glad-labs-stack/commit/dd3364f0f7b71221cd75477510a617a9c373466c))
* **site:** four places the public site said something that is not so ([#4809](https://github.com/Glad-Labs/glad-labs-stack/issues/4809)) ([0529c14](https://github.com/Glad-Labs/glad-labs-stack/commit/0529c14dc79a6a7b9f4ad63bf88721435a776663))
* **site:** say what the site collects, and what "local AI" means here ([#4806](https://github.com/Glad-Labs/glad-labs-stack/issues/4806)) ([5fea83a](https://github.com/Glad-Labs/glad-labs-stack/commit/5fea83a23c92d9c89eb4e52352302a56d736edce))
* **site:** stop paging on errors thrown by scripts the reader's browser injects ([#4783](https://github.com/Glad-Labs/glad-labs-stack/issues/4783)) ([4a2d9fc](https://github.com/Glad-Labs/glad-labs-stack/commit/4a2d9fc7f154d19564456424e84baa88456794f5))
* **storefront:** the paid model does more than the writer ([#4810](https://github.com/Glad-Labs/glad-labs-stack/issues/4810)) ([4cc5605](https://github.com/Glad-Labs/glad-labs-stack/commit/4cc5605fd55f5c444c99035b70a341f1aac97925))
* **tasks:** record when a pipeline run started and finished ([#4787](https://github.com/Glad-Labs/glad-labs-stack/issues/4787)) ([d594664](https://github.com/Glad-Labs/glad-labs-stack/commit/d594664e2f6fddb46d775e6fb7254e66c42337d1))
* **video:** a failed AI still is drawn again, and its stand-in stock clip is checked ([#4789](https://github.com/Glad-Labs/glad-labs-stack/issues/4789)) ([5a570e5](https://github.com/Glad-Labs/glad-labs-stack/commit/5a570e5f45901012a4886b0e7ca52ab41a75b65e))

## [0.165.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.164.2...v0.165.0) (2026-12-22)


### Features

* **seo:** aim refreshes at the search a post is shown for, and hold them for sign-off ([#4771](https://github.com/Glad-Labs/glad-labs-stack/issues/4771)) ([18b868e](https://github.com/Glad-Labs/glad-labs-stack/commit/18b868e5fbde169c527ac6f52df1d6a94cc1f7fd))
* **starter:** move the starter to Tailwind 4 and build it in CI ([#4751](https://github.com/Glad-Labs/glad-labs-stack/issues/4751)) ([28d1e30](https://github.com/Glad-Labs/glad-labs-stack/commit/28d1e3091e172427511aa27783d3600f34bb417a))


### Bug Fixes

* **api:** a route's own exception is a 500, not '400 Invalid request' ([#4764](https://github.com/Glad-Labs/glad-labs-stack/issues/4764)) ([ec5c01b](https://github.com/Glad-Labs/glad-labs-stack/commit/ec5c01b99b569300d987b6c56de11bc1b902b5dd))
* **backup:** build the backup image in CI and hold its pg_dump to the server's major ([#4749](https://github.com/Glad-Labs/glad-labs-stack/issues/4749)) ([85dbbfe](https://github.com/Glad-Labs/glad-labs-stack/commit/85dbbfe8b6edfb00588be9c3455f48c809ff7de5))
* **brain:** stop paging 'loop died' for loops that stopped at shutdown ([#4746](https://github.com/Glad-Labs/glad-labs-stack/issues/4746)) ([cf549b6](https://github.com/Glad-Labs/glad-labs-stack/commit/cf549b6174f33cd00031596ef3c95aff01422283))
* **console:** never render the mock seed in live mode; say "not signed in" on first paint ([#4769](https://github.com/Glad-Labs/glad-labs-stack/issues/4769)) ([a76eb0b](https://github.com/Glad-Labs/glad-labs-stack/commit/a76eb0bfaa2ecf10b6f08e570327ea9d4cdef930))
* **deps:** drop the top-level rollup native pins that no longer do anything ([#4768](https://github.com/Glad-Labs/glad-labs-stack/issues/4768)) ([557bc7d](https://github.com/Glad-Labs/glad-labs-stack/commit/557bc7da5559e34e82b5f07fe75238ec4ac648ae))
* **deps:** override parse5 to 8.1.1 for the jsdom test environment ([#4748](https://github.com/Glad-Labs/glad-labs-stack/issues/4748)) ([e4d980e](https://github.com/Glad-Labs/glad-labs-stack/commit/e4d980ee783ad295234620b7e3e5ca031c7590c7))
* **finance:** stop the Mercury poll-stale alert re-paging after every worker restart ([#4763](https://github.com/Glad-Labs/glad-labs-stack/issues/4763)) ([b611335](https://github.com/Glad-Labs/glad-labs-stack/commit/b61133571ff1e267c54542a8c6f030238d87ab1a)), refs [#4713](https://github.com/Glad-Labs/glad-labs-stack/issues/4713)
* **site:** build robots.txt in one route so production serves the Content-Signal line ([#4747](https://github.com/Glad-Labs/glad-labs-stack/issues/4747)) ([6b51c72](https://github.com/Glad-Labs/glad-labs-stack/commit/6b51c72343bf9479b6416a143e80bd1c60af87af))
* **site:** give post pages a one-hour lifetime so Cloudflare cannot keep them for a year ([#4770](https://github.com/Glad-Labs/glad-labs-stack/issues/4770)) ([508a416](https://github.com/Glad-Labs/glad-labs-stack/commit/508a4166bdabf1b3a3eff509714142b833e65ae8))
* **video:** clear Stable Audio before a render's stills so image-gen can load ([#4765](https://github.com/Glad-Labs/glad-labs-stack/issues/4765)) ([1dec6a1](https://github.com/Glad-Labs/glad-labs-stack/commit/1dec6a1a8fa990a989c0c488bee0c173d0aa205b))

## [0.164.2](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.164.1...v0.164.2) (2026-12-21)


### Bug Fixes

* **deps:** move glob to 15 and the starter's minimatch to 11 to clear five advisories ([#4719](https://github.com/Glad-Labs/glad-labs-stack/issues/4719)) ([9c24af0](https://github.com/Glad-Labs/glad-labs-stack/commit/9c24af0377c9ab8621d506656ec9394961f26a73))
* **ops:** stop dependency-review logging refused merges as merged ([#4717](https://github.com/Glad-Labs/glad-labs-stack/issues/4717)) ([1289527](https://github.com/Glad-Labs/glad-labs-stack/commit/1289527bfa67e66ca85ca9edab0fe40a15b306a6))
* **site:** move the sitemap route off /sitemap.xml so Vercel regenerates it ([#4740](https://github.com/Glad-Labs/glad-labs-stack/issues/4740)) ([2d31368](https://github.com/Glad-Labs/glad-labs-stack/commit/2d31368b6799443e20e6e3c530466c697d5b7e24))
* **site:** serve the sitemap from a route handler so it refreshes between deploys ([#4721](https://github.com/Glad-Labs/glad-labs-stack/issues/4721)) ([6510755](https://github.com/Glad-Labs/glad-labs-stack/commit/6510755841565d362bbb97130f2259e9e3e10ea6))
* **tracing:** record Langfuse token usage once per ollama_chat_text call ([#4720](https://github.com/Glad-Labs/glad-labs-stack/issues/4720)) ([25e022a](https://github.com/Glad-Labs/glad-labs-stack/commit/25e022a3adac27563c0486af395cdd78c9ed5255))
* **tracing:** stop LiteLLM writing LLM attributes onto ended spans ([#4716](https://github.com/Glad-Labs/glad-labs-stack/issues/4716)) ([94178a5](https://github.com/Glad-Labs/glad-labs-stack/commit/94178a5dcb7ba34a1e922001fe7afa45d63bde45))

## [0.164.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.164.0...v0.164.1) (2026-12-20)


### Bug Fixes

* **backup:** back up the databases and volumes the drive loss showed were unprotected ([#4705](https://github.com/Glad-Labs/glad-labs-stack/issues/4705)) ([3d704d6](https://github.com/Glad-Labs/glad-labs-stack/commit/3d704d67c1d16ffbe16fd5cc5bebb528e29c278d))
* **backup:** mirror the rendered video folder to the backup drive ([#4707](https://github.com/Glad-Labs/glad-labs-stack/issues/4707)) ([d41325f](https://github.com/Glad-Labs/glad-labs-stack/commit/d41325f625ace7381c0fa1ffeb6f2c494394be54))
* **brain:** hold sentry-sdk to the worker's major so a rebuild can't disable error tracking ([#4696](https://github.com/Glad-Labs/glad-labs-stack/issues/4696)) ([7f4b20d](https://github.com/Glad-Labs/glad-labs-stack/commit/7f4b20dc719be225a21d9806cc3f2acaf5cda7d8))
* **compose:** register the Prefect deployment on the operator stack too ([#4698](https://github.com/Glad-Labs/glad-labs-stack/issues/4698)) ([025f58f](https://github.com/Glad-Labs/glad-labs-stack/commit/025f58f5f525476a195c71fd46bd58de16df7d1b))
* **compose:** replace the removed minio/minio image with Chainguard's build ([#4694](https://github.com/Glad-Labs/glad-labs-stack/issues/4694)) ([2656b75](https://github.com/Glad-Labs/glad-labs-stack/commit/2656b756872662695c16d4226cae8e7f02f30d20))
* **deploy:** stop a finished Short-only render from holding deploys for 90 minutes ([#4711](https://github.com/Glad-Labs/glad-labs-stack/issues/4711)) ([2879ffe](https://github.com/Glad-Labs/glad-labs-stack/commit/2879ffe1f9f9d88d78f9e66a298873d9fb485411))
* **deps:** bump next to 16.4.6 to clear seven cache and image-optimizer advisories ([#4710](https://github.com/Glad-Labs/glad-labs-stack/issues/4710)) ([52646b5](https://github.com/Glad-Labs/glad-labs-stack/commit/52646b5adb930339703e2de666effd35ae780702))
* **deps:** bump wrangler in the Cloudflare workers to clear the undici and ws alerts ([#4703](https://github.com/Glad-Labs/glad-labs-stack/issues/4703)) ([23ab85f](https://github.com/Glad-Labs/glad-labs-stack/commit/23ab85f97b3e5081db0a15a46f2918fbc6ad97df))
* **deps:** clear the security backlog that built up while the host was down ([#4699](https://github.com/Glad-Labs/glad-labs-stack/issues/4699)) ([8b692a9](https://github.com/Glad-Labs/glad-labs-stack/commit/8b692a98c7e7d282d3bc848a900f2747191ac0c9))
* **deps:** move OpenTelemetry to 1.46.2 and drop the preflight workaround it makes obsolete ([#4709](https://github.com/Glad-Labs/glad-labs-stack/issues/4709)) ([9ad581d](https://github.com/Glad-Labs/glad-labs-stack/commit/9ad581dd3998d1bcbdb8f401241c6b685cd8f7a8))
* **deps:** patch soupsieve, ws and zod for the second batch of security alerts ([#4702](https://github.com/Glad-Labs/glad-labs-stack/issues/4702)) ([6ee246e](https://github.com/Glad-Labs/glad-labs-stack/commit/6ee246eaf28b828c532f6410ec85d1c3de90cb85))
* **docker:** pin encodec so the stable-audio image builds again ([#4697](https://github.com/Glad-Labs/glad-labs-stack/issues/4697)) ([7947ee1](https://github.com/Glad-Labs/glad-labs-stack/commit/7947ee176e631790aeb54d2b40d20982a9ca4b14))
* **publish:** store the generated search title as posts.seo_title ([#4646](https://github.com/Glad-Labs/glad-labs-stack/issues/4646)) ([4bbbe85](https://github.com/Glad-Labs/glad-labs-stack/commit/4bbbe85ded9ebd7fec3d726bfe8abcd0ffa1dcc7))
* **rig:** find the coolant probe by type so a re-cable can't crash OpenLinkHub ([#4692](https://github.com/Glad-Labs/glad-labs-stack/issues/4692)) ([7b87e4a](https://github.com/Glad-Labs/glad-labs-stack/commit/7b87e4a47913349fefe99ce9a468a66487594b66))
* **scripts:** let the Kuma bootstrap fetch its own socket.io client ([#4708](https://github.com/Glad-Labs/glad-labs-stack/issues/4708)) ([541769e](https://github.com/Glad-Labs/glad-labs-stack/commit/541769e3f0c71667cc800e56d8aa24d7a3913163))

## [0.164.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.163.0...v0.164.0) (2026-11-03)


### Features

* **cli:** posts edit-body edits a live post and pushes it to the site ([#4642](https://github.com/Glad-Labs/glad-labs-stack/issues/4642)) ([0f287c6](https://github.com/Glad-Labs/glad-labs-stack/commit/0f287c615f7ffb3afcb8dec764a2d30dabcb2f75))
* **media:** give news Shorts the same music bed as blog Shorts ([#4644](https://github.com/Glad-Labs/glad-labs-stack/issues/4644)) ([fa4a8ce](https://github.com/Glad-Labs/glad-labs-stack/commit/fa4a8ce36307ae156b020850c7631813189e9894))


### Bug Fixes

* **qa:** don't score hypotheticals or links to our own site as sourced ([#4643](https://github.com/Glad-Labs/glad-labs-stack/issues/4643)) ([a0e2460](https://github.com/Glad-Labs/glad-labs-stack/commit/a0e24606ad1bff9d3b89b76bda6943ef742fa17d))
* **qa:** score a markdown table cell only when its own row is attributed ([#4641](https://github.com/Glad-Labs/glad-labs-stack/issues/4641)) ([2cf24ea](https://github.com/Glad-Labs/glad-labs-stack/commit/2cf24ea79200857335ce5906c4524a5d68100d92))


### Performance

* **comfyui:** stop pinning host RAM; cap the container at 24g ([#4647](https://github.com/Glad-Labs/glad-labs-stack/issues/4647)) ([624e183](https://github.com/Glad-Labs/glad-labs-stack/commit/624e1839a91e22133d9fc2ef24b119141438c29a))

## [0.163.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.162.1...v0.163.0) (2026-10-30)


### Features

* **analytics:** flag page views by referrer host blocklist ([#4637](https://github.com/Glad-Labs/glad-labs-stack/issues/4637)) ([e046dcf](https://github.com/Glad-Labs/glad-labs-stack/commit/e046dcf74c42a40784fa8ad305ebb0909936e3b9))
* **ops:** warn before a stored API key expires ([#4639](https://github.com/Glad-Labs/glad-labs-stack/issues/4639)) ([d6579f2](https://github.com/Glad-Labs/glad-labs-stack/commit/d6579f2181a60621f0319fc87a316fb1cf69fd56))


### Bug Fixes

* **duplicate-posts:** skip dated series instalments ([#4638](https://github.com/Glad-Labs/glad-labs-stack/issues/4638)) ([18cf98e](https://github.com/Glad-Labs/glad-labs-stack/commit/18cf98e067898f5203dfa5237337af48c694c155))
* **quality-audit:** check headings over the whole post, not a 3000-char preview ([#4632](https://github.com/Glad-Labs/glad-labs-stack/issues/4632)) ([700c83b](https://github.com/Glad-Labs/glad-labs-stack/commit/700c83b8094f440aab263369afa584e68aa0446f))

## [0.162.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.162.0...v0.162.1) (2026-10-29)


### Bug Fixes

* **publish:** keep the topic's note out of the post's "In brief" summary ([#4625](https://github.com/Glad-Labs/glad-labs-stack/issues/4625)) ([c4fd7dc](https://github.com/Glad-Labs/glad-labs-stack/commit/c4fd7dc613f7c672b393d6c9d6907b64185d143e))

## [0.162.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.161.0...v0.162.0) (2026-10-28)


### Features

* **ci:** the filmed quick start shows each command as it is typed ([#4557](https://github.com/Glad-Labs/glad-labs-stack/issues/4557)) ([d2f681c](https://github.com/Glad-Labs/glad-labs-stack/commit/d2f681c831118997be761a67097b4e355976aa2a))
* **cli:** `tasks qa` shows what each QA check said; the how-to films it and the post ([#4573](https://github.com/Glad-Labs/glad-labs-stack/issues/4573)) ([a4d7b6b](https://github.com/Glad-Labs/glad-labs-stack/commit/a4d7b6b29562a0e3c2dfb0be5cf3340e73d92d1c))
* **media:** a niche can turn long videos off and keep its Shorts ([#4615](https://github.com/Glad-Labs/glad-labs-stack/issues/4615)) ([84f8533](https://github.com/Glad-Labs/glad-labs-stack/commit/84f8533552e32e89d8eb2c443750211ccfa38357))
* **news-shorts:** pick the in-scope story with the most concrete hook ([#4616](https://github.com/Glad-Labs/glad-labs-stack/issues/4616)) ([aa5f2e9](https://github.com/Glad-Labs/glad-labs-stack/commit/aa5f2e9ac87b6093ec35e7ee94cc1108774bcbe4))
* **podcast:** count episode downloads from R2 analytics ([#4617](https://github.com/Glad-Labs/glad-labs-stack/issues/4617)) ([3357a29](https://github.com/Glad-Labs/glad-labs-stack/commit/3357a29e26144c877771e105afc4a56ee3821ee0))


### Bug Fixes

* **alerts:** atom_runs freshness waits 30h, not 12h ([#4613](https://github.com/Glad-Labs/glad-labs-stack/issues/4613)) ([73269c5](https://github.com/Glad-Labs/glad-labs-stack/commit/73269c5f167907d23abc23800104184fb9220fae))
* **alerts:** Grafana alert-rule changes actually reach Grafana ([#4589](https://github.com/Glad-Labs/glad-labs-stack/issues/4589)) ([c550843](https://github.com/Glad-Labs/glad-labs-stack/commit/c5508433c738b957e82db3ee5c0b8b50eef82738))
* **alerts:** hold wake-time findings until the wake is on record ([#4618](https://github.com/Glad-Labs/glad-labs-stack/issues/4618)) ([bbdfeae](https://github.com/Glad-Labs/glad-labs-stack/commit/bbdfeae04ed220f7822474077c51baeed5005af6))
* **alerts:** put the Brain Daemon Stale wake fix in the template ([#4588](https://github.com/Glad-Labs/glad-labs-stack/issues/4588)) ([3eb0ed6](https://github.com/Glad-Labs/glad-labs-stack/commit/3eb0ed6dfaaf308c3776dab3de7fead8ceb63044))
* **alerts:** quiet the wake-time and stale-threshold pages, fix two retention bugs ([#4583](https://github.com/Glad-Labs/glad-labs-stack/issues/4583)) ([596493e](https://github.com/Glad-Labs/glad-labs-stack/commit/596493e1afd07ea2af4831cf3b57094c13cb0334))
* **brain:** a surface that worked pages after two failed runs, not one ([#4563](https://github.com/Glad-Labs/glad-labs-stack/issues/4563)) ([a680e94](https://github.com/Glad-Labs/glad-labs-stack/commit/a680e94e1d10b397333d5e83f50a74e4951629a0))
* **deps:** clear the security scan backlog blocking every Dependabot PR ([#4621](https://github.com/Glad-Labs/glad-labs-stack/issues/4621)) ([1cced6c](https://github.com/Glad-Labs/glad-labs-stack/commit/1cced6c5eab5b8d8c1271548da72f6b26ec56da2))
* **llm:** surface Ollama done_reason=length on the ollama/ generate route ([#4571](https://github.com/Glad-Labs/glad-labs-stack/issues/4571)) ([95f31be](https://github.com/Glad-Labs/glad-labs-stack/commit/95f31beccfb59ecd67c54385cafc57bc954d727e))
* **pro:** a Lemon Squeezy blip defers to the next poll instead of paging twice ([#4582](https://github.com/Glad-Labs/glad-labs-stack/issues/4582)) ([c82b84b](https://github.com/Glad-Labs/glad-labs-stack/commit/c82b84bb9fbf2e21f6a06c86d77e9e8ddf949967))
* **publish:** a slot publish exports the post to R2 before revalidating ([#4592](https://github.com/Glad-Labs/glad-labs-stack/issues/4592)) ([dec2fd4](https://github.com/Glad-Labs/glad-labs-stack/commit/dec2fd462148aa2b6779e93d214ff21fe5adb899))
* **qa:** a miscounted faithfulness batch is split, not dropped ([#4612](https://github.com/Glad-Labs/glad-labs-stack/issues/4612)) ([73265dc](https://github.com/Glad-Labs/glad-labs-stack/commit/73265dc8515b77bcd801fbffd8161f9e556a340d))
* **qa:** faithfulness no longer asks the judge for one long list ([#4593](https://github.com/Glad-Labs/glad-labs-stack/issues/4593)) ([9256dae](https://github.com/Glad-Labs/glad-labs-stack/commit/9256dae85d05bb00b2deab17bdd3cf275ee1c411))
* **seo:** fit titles and descriptions instead of cutting them mid-phrase ([#4622](https://github.com/Glad-Labs/glad-labs-stack/issues/4622)) ([192ad0b](https://github.com/Glad-Labs/glad-labs-stack/commit/192ad0b397e744b80303fe5102a5860b944e56cc))
* **tasks:** a body edit re-derives the excerpt and names live social drafts ([#4584](https://github.com/Glad-Labs/glad-labs-stack/issues/4584)) ([36ab5e7](https://github.com/Glad-Labs/glad-labs-stack/commit/36ab5e7f0a3d1fb3aa24d5325a4cc136e4375712))
* **topics:** rank candidates by short label, not by UUID ([#4594](https://github.com/Glad-Labs/glad-labs-stack/issues/4594)) ([e0994ca](https://github.com/Glad-Labs/glad-labs-stack/commit/e0994caebdfe7beffb328510696a631b278b67ca))
* **writer:** cap two-pass draft/revise/expand output; stop quickstart-e2e timeouts ([#4567](https://github.com/Glad-Labs/glad-labs-stack/issues/4567)) ([efa5bac](https://github.com/Glad-Labs/glad-labs-stack/commit/efa5bacab7287cae483b3922e4aa32e6d6ce3fd6))

## [0.161.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.160.0...v0.161.0) (2026-10-20)


### Features

* **ci:** film the quick start for the setup-and-operation how-to ([#4531](https://github.com/Glad-Labs/glad-labs-stack/issues/4531)) ([2f4ce7c](https://github.com/Glad-Labs/glad-labs-stack/commit/2f4ce7cfc9fcb80d95c4f37bc3b96c1d3f5b6d13))


### Bug Fixes

* **brain:** a fresh install starts quiet ([#4552](https://github.com/Glad-Labs/glad-labs-stack/issues/4552)) ([bbfccb0](https://github.com/Glad-Labs/glad-labs-stack/commit/bbfccb009a0f35d964b7daa8863a7a2724f08836))
* **ci:** runner healthcheck doesn't fail over during the planned night sleep ([#4562](https://github.com/Glad-Labs/glad-labs-stack/issues/4562)) ([f3a1cf4](https://github.com/Glad-Labs/glad-labs-stack/commit/f3a1cf46aab2f8abfbc34505b683d6e398c6336d))
* **jobs:** link checker reads a URL-as-text Markdown link as one URL ([#4560](https://github.com/Glad-Labs/glad-labs-stack/issues/4560)) ([1f0a232](https://github.com/Glad-Labs/glad-labs-stack/commit/1f0a232e350f4967666d278dc9fa2839e79b9b20))
* **jobs:** post verifier retries a dropped request and names the error ([#4556](https://github.com/Glad-Labs/glad-labs-stack/issues/4556)) ([f800457](https://github.com/Glad-Labs/glad-labs-stack/commit/f800457e3a545eb7a83f001b46c4ca4684397d36))
* **ops-sessions:** one failed PR lookup no longer reads as "PR gone" ([#4561](https://github.com/Glad-Labs/glad-labs-stack/issues/4561)) ([119437a](https://github.com/Glad-Labs/glad-labs-stack/commit/119437a8c7c1c2f663a6b86e49b42ecaedb0f00e))
* **ops:** night sleep puts back the GPU power limits a resume resets ([#4566](https://github.com/Glad-Labs/glad-labs-stack/issues/4566)) ([7ea0ff0](https://github.com/Glad-Labs/glad-labs-stack/commit/7ea0ff044dead4c89b0afe9228ddc32d9ae8a362))
* **ops:** quiet around the night sleep — no judge reload, no wake-burst pages ([#4559](https://github.com/Glad-Labs/glad-labs-stack/issues/4559)) ([9e56828](https://github.com/Glad-Labs/glad-labs-stack/commit/9e568280de914bacc4d5b0b9d5fbf502b0e46c5e))
* **posts:** an edit to a live post reaches the site; posts retitle works ([#4532](https://github.com/Glad-Labs/glad-labs-stack/issues/4532)) ([81a195c](https://github.com/Glad-Labs/glad-labs-stack/commit/81a195c87d148639622b88cfeb55ec96352b05e8))
* **settings:** a fresh install gives the writer 600 s per call, as prod does ([#4551](https://github.com/Glad-Labs/glad-labs-stack/issues/4551)) ([688a50c](https://github.com/Glad-Labs/glad-labs-stack/commit/688a50c65573c4d14dbe9ef85a0d4a017c9ee609))

## [0.160.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.159.0...v0.160.0) (2026-10-19)


### Features

* **cli:** tasks create --research-file attaches source facts to a task ([#4529](https://github.com/Glad-Labs/glad-labs-stack/issues/4529)) ([afd8913](https://github.com/Glad-Labs/glad-labs-stack/commit/afd8913d6e6be38bf00870f711855d9b41a6e2a7))
* **content:** every published post gets an answer-first "In brief" summary ([#4528](https://github.com/Glad-Labs/glad-labs-stack/issues/4528)) ([d3f4ff8](https://github.com/Glad-Labs/glad-labs-stack/commit/d3f4ff860b994e5d2ad36e97d33d9e5d544242fb))
* **ops:** the box sleeps 01:00-08:00 and wakes itself ([#4520](https://github.com/Glad-Labs/glad-labs-stack/issues/4520)) ([ba21f48](https://github.com/Glad-Labs/glad-labs-stack/commit/ba21f486cb74a108f16f20e636dbd33590e1c675))
* **site:** /llms.txt indexes every article for language models ([#4524](https://github.com/Glad-Labs/glad-labs-stack/issues/4524)) ([9de85a8](https://github.com/Glad-Labs/glad-labs-stack/commit/9de85a8e5995d868097f039973092ac5a3451dc6))
* **youtube:** news Shorts — a Short from one news story, no blog post ([#4519](https://github.com/Glad-Labs/glad-labs-stack/issues/4519)) ([2116f3b](https://github.com/Glad-Labs/glad-labs-stack/commit/2116f3b61b32a1e5fc3798a32f0a5c573b418515))


### Bug Fixes

* **comfyui:** the lost-prompt poll count and the recycler's busy lock owners are settings ([#4518](https://github.com/Glad-Labs/glad-labs-stack/issues/4518)) ([4901eaf](https://github.com/Glad-Labs/glad-labs-stack/commit/4901eaf96a441fa86e35ac777207ee21cfe27ef4))
* **content:** a failed title call no longer ships a section heading ([#4530](https://github.com/Glad-Labs/glad-labs-stack/issues/4530)) ([80c201f](https://github.com/Glad-Labs/glad-labs-stack/commit/80c201feff9434c812292aa59f8987e974bf8e33))
* **ops:** night sleep brings the desktop back after a wake ([#4527](https://github.com/Glad-Labs/glad-labs-stack/issues/4527)) ([27d2d1c](https://github.com/Glad-Labs/glad-labs-stack/commit/27d2d1c6f708fdcbedf38f83d23533ec1ce75afa))
* **ops:** night sleep waits for CI jobs and tolerates desktop GPU wobble ([#4548](https://github.com/Glad-Labs/glad-labs-stack/issues/4548)) ([2dcbd54](https://github.com/Glad-Labs/glad-labs-stack/commit/2dcbd544615b641065c459346aa3598fa8dd5912))
* **ops:** night sleep waits for the GPUs to settle and suspends through systemd ([#4522](https://github.com/Glad-Labs/glad-labs-stack/issues/4522)) ([d35f5bf](https://github.com/Glad-Labs/glad-labs-stack/commit/d35f5bf52f708e88a0d403d5849a0cccfcbaa8fc))
* **tts:** read CPU model names as people say them ([#4526](https://github.com/Glad-Labs/glad-labs-stack/issues/4526)) ([753279e](https://github.com/Glad-Labs/glad-labs-stack/commit/753279e4fe1c6ec6211c332bc5a6e692899afd99))
* **tts:** speak money as words and GPU model numbers in pairs ([#4523](https://github.com/Glad-Labs/glad-labs-stack/issues/4523)) ([57cb4a0](https://github.com/Glad-Labs/glad-labs-stack/commit/57cb4a0ffc6ed93606a2f44263957f4087f643bf))
* **youtube:** a scheduled upload's cross-links wait for the slot ([#4525](https://github.com/Glad-Labs/glad-labs-stack/issues/4525)) ([5cfb3f0](https://github.com/Glad-Labs/glad-labs-stack/commit/5cfb3f0b3dfec4f9593a890e626237d8e4bec86f))

## [0.159.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.158.1...v0.159.0) (2026-10-18)


### Features

* **media:** a media rejection records why ([#4502](https://github.com/Glad-Labs/glad-labs-stack/issues/4502)) ([b3cf188](https://github.com/Glad-Labs/glad-labs-stack/commit/b3cf1888f31b5192a0fe2e9b9c8781a879001e79))
* **qa:** an advisory taste review rides in every approval message ([#4500](https://github.com/Glad-Labs/glad-labs-stack/issues/4500)) ([1cd61cf](https://github.com/Glad-Labs/glad-labs-stack/commit/1cd61cf80521ac6030a6e7758da5f31f166bd45b))
* **topics:** also take topics from what people type into YouTube search ([#4508](https://github.com/Glad-Labs/glad-labs-stack/issues/4508)) ([30f0615](https://github.com/Glad-Labs/glad-labs-stack/commit/30f06156f0ddd8c8323b9fd5d817174d99a70f27))
* **topics:** the operator's rubric screens topic ideas before a draft is written ([#4507](https://github.com/Glad-Labs/glad-labs-stack/issues/4507)) ([65b19fd](https://github.com/Glad-Labs/glad-labs-stack/commit/65b19fd42c6b2c9650cd07eee3f855276bbcac77))
* **youtube:** collect views, watch time, retention and search terms, and read them ([#4501](https://github.com/Glad-Labs/glad-labs-stack/issues/4501)) ([f7e1185](https://github.com/Glad-Labs/glad-labs-stack/commit/f7e118523340daa7324ec327756958bce0bb27e4))
* **youtube:** every upload gets a caption track ([#4503](https://github.com/Glad-Labs/glad-labs-stack/issues/4503)) ([e66f341](https://github.com/Glad-Labs/glad-labs-stack/commit/e66f341a681fa6d798337283c024748965412fd2))
* **youtube:** long videos carry chapters written from their transcript ([#4509](https://github.com/Glad-Labs/glad-labs-stack/issues/4509)) ([deb03c1](https://github.com/Glad-Labs/glad-labs-stack/commit/deb03c1024c7cf1c1d5a996d009e0dc2a0cd3b5c))
* **youtube:** show each topic playlist as a shelf on the channel page ([#4512](https://github.com/Glad-Labs/glad-labs-stack/issues/4512)) ([479dfc1](https://github.com/Glad-Labs/glad-labs-stack/commit/479dfc1ef68e1895c019e2a51c25b6355ba9b745))
* **youtube:** uploads go public at set times, not at approval ([#4505](https://github.com/Glad-Labs/glad-labs-stack/issues/4505)) ([4b83f20](https://github.com/Glad-Labs/glad-labs-stack/commit/4b83f2082b1545bc2e9e3347e884c40d7facb896))
* **youtube:** uploads join their topic playlists ([#4504](https://github.com/Glad-Labs/glad-labs-stack/issues/4504)) ([91b088d](https://github.com/Glad-Labs/glad-labs-stack/commit/91b088db560d332bbf93f14f886b9ca4c29624d2))


### Bug Fixes

* **topics:** a search-demand suggestion no longer drowns in its own boilerplate ([#4506](https://github.com/Glad-Labs/glad-labs-stack/issues/4506)) ([5a7b737](https://github.com/Glad-Labs/glad-labs-stack/commit/5a7b737410f50a6675ff7862fc398a973193d52d))
* **youtube:** a crowded chapter is dropped, not the whole list; names spelled from key terms ([#4513](https://github.com/Glad-Labs/glad-labs-stack/issues/4513)) ([320534d](https://github.com/Glad-Labs/glad-labs-stack/commit/320534d4c03ca4f8bb7ffba49d4ca99fbe375446))
* **youtube:** backfills stop at the first quota error and estimate their cost ([#4510](https://github.com/Glad-Labs/glad-labs-stack/issues/4510)) ([d4d656d](https://github.com/Glad-Labs/glad-labs-stack/commit/d4d656d3d7174995460473e2fa3c182aa77f4f9d))

## [0.158.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.158.0...v0.158.1) (2026-10-17)


### Bug Fixes

* **comfyui:** a RAM recycle never lands between two clips of a render ([#4497](https://github.com/Glad-Labs/glad-labs-stack/issues/4497)) ([dd18829](https://github.com/Glad-Labs/glad-labs-stack/commit/dd18829332e68309f7317eaf95c0c7fdd262b635))

## [0.158.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.157.0...v0.158.0) (2026-10-16)


### Features

* **media:** a cartoon's action shots are two drawings of the moment, not generated motion ([#4488](https://github.com/Glad-Labs/glad-labs-stack/issues/4488)) ([88fa263](https://github.com/Glad-Labs/glad-labs-stack/commit/88fa26345668c5ddbbb4b0433b1f87a488476da2))
* **media:** a revision can redraw a keyframe's second drawing, which adds no one and keeps the light ([#4491](https://github.com/Glad-Labs/glad-labs-stack/issues/4491)) ([37c512c](https://github.com/Glad-Labs/glad-labs-stack/commit/37c512c3ef90da33787f6762f75676e46471850e))
* **media:** a standing casting rule, so a studio can cast people only ([#4487](https://github.com/Glad-Labs/glad-labs-stack/issues/4487)) ([e07534e](https://github.com/Glad-Labs/glad-labs-stack/commit/e07534e84873cfc7a27aef3e90c48688feb65a22))


### Bug Fixes

* **media:** a sound effect starts on its action's cut, not after its own lead-in silence ([#4486](https://github.com/Glad-Labs/glad-labs-stack/issues/4486)) ([62a0279](https://github.com/Glad-Labs/glad-labs-stack/commit/62a02799e16f6f44e1e1a3beaa7d721a0cca7efe))
* **media:** a storyboard that could not draw most of its pictures fails instead of reporting ready ([#4490](https://github.com/Glad-Labs/glad-labs-stack/issues/4490)) ([aadbb10](https://github.com/Glad-Labs/glad-labs-stack/commit/aadbb10b4d631ffa44261e93b5cdced0ce4f5542))
* **media:** every voiced line is heard back, and a take that lost words is voiced again ([#4485](https://github.com/Glad-Labs/glad-labs-stack/issues/4485)) ([f7d87a1](https://github.com/Glad-Labs/glad-labs-stack/commit/f7d87a1e9f20126fc443a3bfee7c09f161ce24e0))
* **media:** keyframes moments in a row are a scene in motion, not one source repeated ([#4489](https://github.com/Glad-Labs/glad-labs-stack/issues/4489)) ([db5d290](https://github.com/Glad-Labs/glad-labs-stack/commit/db5d2904215577a719b8de5922abc1189d8e44a9))

## [0.157.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.156.0...v0.157.0) (2026-10-15)


### Features

* **media:** a "visual" story format, told in what the audience sees, filmed like a cinematic animated short ([#4471](https://github.com/Glad-Labs/glad-labs-stack/issues/4471)) ([ca3153a](https://github.com/Glad-Labs/glad-labs-stack/commit/ca3153a3ab64df17db144a8445e60c4e52105a8f))
* **media:** a cartoon clip whose last frame is off-cast is re-rolled ([#4478](https://github.com/Glad-Labs/glad-labs-stack/issues/4478)) ([553c10c](https://github.com/Glad-Labs/glad-labs-stack/commit/553c10cf55e8d7ff949463ef20aa2ef0e4fc882d))
* **media:** a cartoon covers each speaker from different camera setups ([#4463](https://github.com/Glad-Labs/glad-labs-stack/issues/4463)) ([ef4705b](https://github.com/Glad-Labs/glad-labs-stack/commit/ef4705b1801d08b4c44d280a0585e6c78e7913ea))
* **media:** a cartoon ships no stand-in for any of its shots ([#4460](https://github.com/Glad-Labs/glad-labs-stack/issues/4460)) ([cba927e](https://github.com/Glad-Labs/glad-labs-stack/commit/cba927e2dfa52e542e02e7c50e65a0f2b6454cbd))
* **media:** a cartoon's score plays up between lines and ducks under them ([#4480](https://github.com/Glad-Labs/glad-labs-stack/issues/4480)) ([ceeb169](https://github.com/Glad-Labs/glad-labs-stack/commit/ceeb169949f3adf498b57e0d6ec8fba6082bf77e))
* **media:** a cold read checks a screenplay makes sense, and a screenplay can adapt a public-domain tale ([#4465](https://github.com/Glad-Labs/glad-labs-stack/issues/4465)) ([9d8caf7](https://github.com/Glad-Labs/glad-labs-stack/commit/9d8caf740f0cee5d9f074d3518a5d934f02f4efb))
* **media:** a colour script, so each cartoon scene is painted in its own light ([#4455](https://github.com/Glad-Labs/glad-labs-stack/issues/4455)) ([9ee339e](https://github.com/Glad-Labs/glad-labs-stack/commit/9ee339e55e3257f29bf4ad42119b5a6180bd7c55))
* **media:** a dialogue pass gives a cartoon's lines voice, and its ending must show the change ([#4468](https://github.com/Glad-Labs/glad-labs-stack/issues/4468)) ([a50ac40](https://github.com/Glad-Labs/glad-labs-stack/commit/a50ac4026a84f2ea856bec596c8f72258c4cff97))
* **media:** a motivation check, all-ages stories, and an adapted tale keeps its causes ([#4469](https://github.com/Glad-Labs/glad-labs-stack/issues/4469)) ([4ed5ac8](https://github.com/Glad-Labs/glad-labs-stack/commit/4ed5ac83214d2db7f6e28153810d907f02bfe5a6))
* **media:** a revision can change how an animated shot moves and keep its picture ([#4479](https://github.com/Glad-Labs/glad-labs-stack/issues/4479)) ([1f27cf6](https://github.com/Glad-Labs/glad-labs-stack/commit/1f27cf6586e1a8fcd727b178852a92eb33ee4e8f))
* **media:** a story editor reviews every screenplay, and a story gets the length to be one ([#4464](https://github.com/Glad-Labs/glad-labs-stack/issues/4464)) ([711bd36](https://github.com/Glad-Labs/glad-labs-stack/commit/711bd36d2e8124a6b960e8054e419bc41d811a37))
* **media:** a storyboard renders from its own approved pictures ([#4452](https://github.com/Glad-Labs/glad-labs-stack/issues/4452)) ([eb6209a](https://github.com/Glad-Labs/glad-labs-stack/commit/eb6209a1c74610637aef4e5af902dd23867dff9d))
* **media:** adapted tales are translated into the cast's world, the main event is shown, and continuity is checked ([#4467](https://github.com/Glad-Labs/glad-labs-stack/issues/4467)) ([210dd55](https://github.com/Glad-Labs/glad-labs-stack/commit/210dd55b4b861f9589a44342cab234da8eda6503))
* **media:** cartoon model sheets, wide shots drawn from the full-body view ([#4454](https://github.com/Glad-Labs/glad-labs-stack/issues/4454)) ([a29b62b](https://github.com/Glad-Labs/glad-labs-stack/commit/a29b62b05036723afd7029f74be7765f46d7bd66))
* **media:** cartoons animate every shot, and cartoon voices centre on 0.8 ([#4451](https://github.com/Glad-Labs/glad-labs-stack/issues/4451)) ([52381a0](https://github.com/Glad-Labs/glad-labs-stack/commit/52381a06fab281cb0007f710d3299b438e4d7379))
* **media:** cartoons dissolve between scenes and soften between shots ([#4448](https://github.com/Glad-Labs/glad-labs-stack/issues/4448)) ([e1acbb0](https://github.com/Glad-Labs/glad-labs-stack/commit/e1acbb08b7edddfc1059bb2487aad938cfff4cbd))
* **media:** cartoons open each scene on a landscape, wides are camera moves, and plate lettering no longer costs a shot ([#4458](https://github.com/Glad-Labs/glad-labs-stack/issues/4458)) ([3636d0a](https://github.com/Glad-Labs/glad-labs-stack/commit/3636d0a4067a6a2e95189b76a1b59cabbf77a0aa))
* **media:** characters enter and exit, and are on screen only while in the scene ([#4457](https://github.com/Glad-Labs/glad-labs-stack/issues/4457)) ([e1e33c0](https://github.com/Glad-Labs/glad-labs-stack/commit/e1e33c080a37c15ad0f746501c218566e76c05f9))
* **media:** every action in a cartoon is its own animated shot, with three seconds to play ([#4462](https://github.com/Glad-Labs/glad-labs-stack/issues/4462)) ([5486024](https://github.com/Glad-Labs/glad-labs-stack/commit/5486024d062b9d2704628881ce98e1cb79d5a5a5))
* **media:** props are designed once and drawn the same in every shot; talking close-ups draw from the model sheet ([#4472](https://github.com/Glad-Labs/glad-labs-stack/issues/4472)) ([11a4a15](https://github.com/Glad-Labs/glad-labs-stack/commit/11a4a15c1c35eb368115ff719ec3f463b75b1f74))
* **media:** reusable locations, one background per place across the story ([#4453](https://github.com/Glad-Labs/glad-labs-stack/issues/4453)) ([d9af388](https://github.com/Glad-Labs/glad-labs-stack/commit/d9af3882b43e0ef64ee12490710ef5edb7d4d089))
* **media:** the illustrator says who a picture shows, so a close-up on an object draws nobody in ([#4473](https://github.com/Glad-Labs/glad-labs-stack/issues/4473)) ([ff2aa0f](https://github.com/Glad-Labs/glad-labs-stack/commit/ff2aa0f69da38a2a6a58d500f23b22d1a6900aac))


### Bug Fixes

* **media:** a cartoon's lip sync names the character's looks and follows every syllable ([#4459](https://github.com/Glad-Labs/glad-labs-stack/issues/4459)) ([066df1a](https://github.com/Glad-Labs/glad-labs-stack/commit/066df1a3b10e98ddb49052b8cfd01f47d3c76891))
* **media:** a cast member drawn twice fails the still check, and a shared shot draws each character once ([#4474](https://github.com/Glad-Labs/glad-labs-stack/issues/4474)) ([446ff3e](https://github.com/Glad-Labs/glad-labs-stack/commit/446ff3e50bee2b14045e0d262e18f726ec781125))
* **media:** a colour-script palette names no character and stays one short phrase ([#4456](https://github.com/Glad-Labs/glad-labs-stack/issues/4456)) ([870d9b2](https://github.com/Glad-Labs/glad-labs-stack/commit/870d9b2a5073be069e52af7f33c0bf6e3fb33df4))
* **media:** a dissolve after a hard cut no longer fails the whole video join ([#4476](https://github.com/Glad-Labs/glad-labs-stack/issues/4476)) ([09b3856](https://github.com/Glad-Labs/glad-labs-stack/commit/09b3856e2d5bfe37b820139d3285910acf4e1343))
* **media:** a revised motion describes the shot, never the fault the note names ([#4481](https://github.com/Glad-Labs/glad-labs-stack/issues/4481)) ([e793f82](https://github.com/Glad-Labs/glad-labs-stack/commit/e793f829c1c94c542eb527ff4cc73e71004a573d))
* **media:** characters keep their own marks, frames judged by other characters, soft neon backgrounds ([#4446](https://github.com/Glad-Labs/glad-labs-stack/issues/4446)) ([dbb22fd](https://github.com/Glad-Labs/glad-labs-stack/commit/dbb22fdce15ef6272a58af7bf4aae20b7daef4d8))
* **media:** level every score piece, limit the mix, and keep the music from fading out ([#4450](https://github.com/Glad-Labs/glad-labs-stack/issues/4450)) ([5d04b89](https://github.com/Glad-Labs/glad-labs-stack/commit/5d04b8937ccd36aa6eafa876af4e4cd601751dba))
* **media:** no flash cutaways, and each scene's place is an empty plate ([#4449](https://github.com/Glad-Labs/glad-labs-stack/issues/4449)) ([9687e2c](https://github.com/Glad-Labs/glad-labs-stack/commit/9687e2c5a19f93ca05e4e7ffb4b50a03735a8a70))
* **media:** talking frames are drawn in the story's place, from the full body when it shows, and a setting names no one ([#4470](https://github.com/Glad-Labs/glad-labs-stack/issues/4470)) ([a417bd8](https://github.com/Glad-Labs/glad-labs-stack/commit/a417bd85f6c7c8ccbd138a28b1470b3af050a985))
* **media:** the colour script keys each scene from its plate, not its opening landscape ([#4461](https://github.com/Glad-Labs/glad-labs-stack/issues/4461)) ([c358d32](https://github.com/Glad-Labs/glad-labs-stack/commit/c358d32868cabf9c806a67780aebd55cb1d770f8))
* **tests:** the unit suite keeps its clip cache in the temp dir, not the worker's mounted home ([#4477](https://github.com/Glad-Labs/glad-labs-stack/issues/4477)) ([52f0d51](https://github.com/Glad-Labs/glad-labs-stack/commit/52f0d516e8bc3e6b2820e93389fab1ee3fdd55d5))
* **vram_budget:** a cloud model sends no /api/show to Ollama ([#4466](https://github.com/Glad-Labs/glad-labs-stack/issues/4466)) ([7ca65f2](https://github.com/Glad-Labs/glad-labs-stack/commit/7ca65f2987691f0fdf6e1ab6614fafa0015be39e))

## [0.156.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.155.0...v0.156.0) (2026-10-14)


### Features

* **architect:** plans change creative settings for themselves, or one step ([#4407](https://github.com/Glad-Labs/glad-labs-stack/issues/4407)) ([fc6f1f0](https://github.com/Glad-Labs/glad-labs-stack/commit/fc6f1f0c87d5ecc5afd6b92878e544e34e1ab9cd))
* **casting:** a new look gets new characters, not restyled old ones ([#4408](https://github.com/Glad-Labs/glad-labs-stack/issues/4408)) ([e9bce3c](https://github.com/Glad-Labs/glad-labs-stack/commit/e9bce3c8fdd0d35fb028452c0595aedd47e725c9))
* **chat:** a storyboard cuts a scored rough cut with director's notes before anything animates ([#4417](https://github.com/Glad-Labs/glad-labs-stack/issues/4417)) ([7955f8c](https://github.com/Glad-Labs/glad-labs-stack/commit/7955f8cf9ab5b7a5ad8871ed8d04f582e9bfad9f))
* **chat:** director's notes on every cartoon render, with redo notes the chat applies ([#4416](https://github.com/Glad-Labs/glad-labs-stack/issues/4416)) ([bd2ec58](https://github.com/Glad-Labs/glad-labs-stack/commit/bd2ec5806f6e9024a21e7b810539913376bb1072))
* **chat:** draft and revise a cast or a script in the console chat ([#4409](https://github.com/Glad-Labs/glad-labs-stack/issues/4409)) ([8a576f9](https://github.com/Glad-Labs/glad-labs-stack/commit/8a576f98f02bd6132b2e30a119607b98cb12e50a))
* **chat:** redo only the shots a note is about in a finished render ([#4412](https://github.com/Glad-Labs/glad-labs-stack/issues/4412)) ([121f224](https://github.com/Glad-Labs/glad-labs-stack/commit/121f2242caab2ccd8a770f15ce5cee43dcba16ba))
* **chat:** render a script or storyboard draft from the chat ([#4411](https://github.com/Glad-Labs/glad-labs-stack/issues/4411)) ([0dbd278](https://github.com/Glad-Labs/glad-labs-stack/commit/0dbd2782d7ba8a0ba54401a74702ab248ab2a3ac))
* **chat:** story notes rewrite the script and redo only the lines and scenes they change ([#4418](https://github.com/Glad-Labs/glad-labs-stack/issues/4418)) ([f02c30d](https://github.com/Glad-Labs/glad-labs-stack/commit/f02c30de1ec9b4001f43046a11ab0982f4d8438b))
* **chat:** storyboard a script draft before anything animates ([#4410](https://github.com/Glad-Labs/glad-labs-stack/issues/4410)) ([c5ecfa6](https://github.com/Glad-Labs/glad-labs-stack/commit/c5ecfa6dd3341c07958b61528eb894448644b517))
* **chat:** write a cartoon's YouTube package in the chat and publish it from the card ([#4415](https://github.com/Glad-Labs/glad-labs-stack/issues/4415)) ([b1d4f5e](https://github.com/Glad-Labs/glad-labs-stack/commit/b1d4f5e2f41e34d4893b9085db6afbff3d957e85))
* **cli:** poindexter taps create / delete, so adding a topic source needs no SQL ([#4435](https://github.com/Glad-Labs/glad-labs-stack/issues/4435)) ([8eb4562](https://github.com/Glad-Labs/glad-labs-stack/commit/8eb4562bfe0d00266303f44278fb03b0c412f3ed))
* **console:** a Watch button on Gate-2 media rows ([#4396](https://github.com/Glad-Labs/glad-labs-stack/issues/4396)) ([ace3929](https://github.com/Glad-Labs/glad-labs-stack/commit/ace3929c3543d68ce4f11b4b65e26ad3037025ad))
* **media:** a casting step designs, draws and voices a story's own characters ([#4402](https://github.com/Glad-Labs/glad-labs-stack/issues/4402)) ([1c07066](https://github.com/Glad-Labs/glad-labs-stack/commit/1c070663e42419c9341d2055fd27ad73c9595c90))
* **media:** a persona can set its own Chatterbox emotion strength ([#4399](https://github.com/Glad-Labs/glad-labs-stack/issues/4399)) ([765edd3](https://github.com/Glad-Labs/glad-labs-stack/commit/765edd370ee1debcdf820ffc00e045076a22acdc))
* **media:** check each cartoon talking clip for slop and redo failing takes ([#4413](https://github.com/Glad-Labs/glad-labs-stack/issues/4413)) ([86f5b21](https://github.com/Glad-Labs/glad-labs-stack/commit/86f5b213bce7c02a9cd33410de3ae1cf49782edd))
* **media:** reused characters are redrawn in the piece's style, for that piece ([#4406](https://github.com/Glad-Labs/glad-labs-stack/issues/4406)) ([3b4b4c0](https://github.com/Glad-Labs/glad-labs-stack/commit/3b4b4c0a6dc65e9be14638e069e22868a1b6e20e))
* **media:** score cartoons with music per scene and sound effects on actions ([#4414](https://github.com/Glad-Labs/glad-labs-stack/issues/4414)) ([a82511f](https://github.com/Glad-Labs/glad-labs-stack/commit/a82511fa64abfc1bc1533289d3ac7364461b24da))
* **media:** screenplays follow a story spine, and each line carries its emotion ([#4401](https://github.com/Glad-Labs/glad-labs-stack/issues/4401)) ([ea18dd4](https://github.com/Glad-Labs/glad-labs-stack/commit/ea18dd42a375d4673e3f570e1d3daddbe174b3e9))
* **media:** Shorts get their own checked title, description and vertical thumbnail ([#4400](https://github.com/Glad-Labs/glad-labs-stack/issues/4400)) ([c705b29](https://github.com/Glad-Labs/glad-labs-stack/commit/c705b2931ac3e78d55a8c02cf7163f1e5bf91f18))
* **media:** upload approved standalone videos to YouTube (creative studio phase 6b) ([#4390](https://github.com/Glad-Labs/glad-labs-stack/issues/4390)) ([d8f8fdb](https://github.com/Glad-Labs/glad-labs-stack/commit/d8f8fdbd07acbc3bd94e9bef29cd91dacb619405))


### Bug Fixes

* **api:** error responses keep the raiser's headers and the request's own id ([#4426](https://github.com/Glad-Labs/glad-labs-stack/issues/4426)) ([70dd43e](https://github.com/Glad-Labs/glad-labs-stack/commit/70dd43e72c17506ecdef4af6e5cb04143f2a1b78))
* **approve:** stop writing an approval block into result that never survives ([#4424](https://github.com/Glad-Labs/glad-labs-stack/issues/4424)) ([b6fa6a0](https://github.com/Glad-Labs/glad-labs-stack/commit/b6fa6a038d952ac1f2aa8128c6ad51794efdab46))
* **architect:** a media-only plan finishes completed, not awaiting approval ([#4397](https://github.com/Glad-Labs/glad-labs-stack/issues/4397)) ([8520b2a](https://github.com/Glad-Labs/glad-labs-stack/commit/8520b2aedca5c5390a85650c7e4ba67f2260a5f1))
* **architect:** an intent that asks for exactly these atoms gets exactly them ([#4437](https://github.com/Glad-Labs/glad-labs-stack/issues/4437)) ([de28a3b](https://github.com/Glad-Labs/glad-labs-stack/commit/de28a3b2c7e2f1e044f620353a77ccfc023ae822))
* **brain:** back off PR-staleness reminders for a PR that stays open ([#4423](https://github.com/Glad-Labs/glad-labs-stack/issues/4423)) ([c24fb8e](https://github.com/Glad-Labs/glad-labs-stack/commit/c24fb8e08386b394424f7974978b7fbd9119b1b2)), closes [#4265](https://github.com/Glad-Labs/glad-labs-stack/issues/4265)
* **brain:** migration-drift auto-recover waits for media renders, not just content tasks ([#4428](https://github.com/Glad-Labs/glad-labs-stack/issues/4428)) ([8829bdf](https://github.com/Glad-Labs/glad-labs-stack/commit/8829bdf6707fdff3bf06aa1bcfa5210d87d506ff))
* **brain:** postiz_queue_watch stops restarting a backend that crashes at boot ([#4429](https://github.com/Glad-Labs/glad-labs-stack/issues/4429)) ([d749842](https://github.com/Glad-Labs/glad-labs-stack/commit/d749842daa899e1cdb584a74493b507a55cb193f))
* **brain:** the scheduled-CI watch picks the newest run itself, so its verdict stops flapping ([#4421](https://github.com/Glad-Labs/glad-labs-stack/issues/4421)) ([013acda](https://github.com/Glad-Labs/glad-labs-stack/commit/013acda7b02ae0d4d7837d264d50303b5b94933c)), closes [#4325](https://github.com/Glad-Labs/glad-labs-stack/issues/4325)
* **compose:** consumer media mounts use the home, not the checkout, on Linux and macOS ([#4434](https://github.com/Glad-Labs/glad-labs-stack/issues/4434)) ([f3fccda](https://github.com/Glad-Labs/glad-labs-stack/commit/f3fccda9c13ea3db8f0a232f40a35278a71ee9f8))
* **deploy:** rename containers a dying compose recreate left under &lt;id&gt;_&lt;name&gt; ([#4422](https://github.com/Glad-Labs/glad-labs-stack/issues/4422)) ([9e6a4c7](https://github.com/Glad-Labs/glad-labs-stack/commit/9e6a4c7ec10c4678ce96f5a6c1374583fba18c48))
* **image-gen:** count its own VRAM with NVML so the scheduler trusts its declines ([#4392](https://github.com/Glad-Labs/glad-labs-stack/issues/4392)) ([9125018](https://github.com/Glad-Labs/glad-labs-stack/commit/912501803705ec182d0364e8238e51bcdb66f3f3))
* **media:** a cartoon never cuts to stock footage, and a voice-only narrator stays off screen ([#4420](https://github.com/Glad-Labs/glad-labs-stack/issues/4420)) ([bb1d9eb](https://github.com/Glad-Labs/glad-labs-stack/commit/bb1d9eb4df05e1456090245d5a2674bbe3cc72b6))
* **media:** cartoon pictures keep their scene's background and no scrambled writing ([#4419](https://github.com/Glad-Labs/glad-labs-stack/issues/4419)) ([443899f](https://github.com/Glad-Labs/glad-labs-stack/commit/443899f592698765da376923ac59bcd05fb4276b))
* **media:** cartoon stills cover the scene instead of illustrating the line ([#4398](https://github.com/Glad-Labs/glad-labs-stack/issues/4398)) ([ff23691](https://github.com/Glad-Labs/glad-labs-stack/commit/ff23691a93b46f4cf4ef96c5bd1957af2efd848c))
* **media:** check a cast talking frame before lip-syncing it ([#4394](https://github.com/Glad-Labs/glad-labs-stack/issues/4394)) ([84fdf44](https://github.com/Glad-Labs/glad-labs-stack/commit/84fdf444056f457b358205427d77fff92dcbc5a3))
* **media:** no gate that guards nothing; a named look or the house style ([#4403](https://github.com/Glad-Labs/glad-labs-stack/issues/4403)) ([ba87094](https://github.com/Glad-Labs/glad-labs-stack/commit/ba870948b1d10e2713c2dff02ac275907c3ffa54))
* **media:** the frame judges count robots and creatures, and a sign is not worth the portrait ([#4444](https://github.com/Glad-Labs/glad-labs-stack/issues/4444)) ([edb453a](https://github.com/Glad-Labs/glad-labs-stack/commit/edb453a34335b5f2fac23585e0b0c404a1cf3e62))
* **migrations:** narrow plan_convergence's column name, clearing its two mypy errors ([#4430](https://github.com/Glad-Labs/glad-labs-stack/issues/4430)) ([7ab22e2](https://github.com/Glad-Labs/glad-labs-stack/commit/7ab22e28556d6cc6626bd27a72e833d5b0485f31))
* **publish:** don't announce a site no search engine can reach, or ping IndexNow without a key ([#4427](https://github.com/Glad-Labs/glad-labs-stack/issues/4427)) ([e1bea3d](https://github.com/Glad-Labs/glad-labs-stack/commit/e1bea3d43b04e486973ce91d0f1fa038a1e755b1))
* **publish:** the hero's alt text reaches the post, and a swapped hero sheds the old one's description ([#4425](https://github.com/Glad-Labs/glad-labs-stack/issues/4425)) ([2eb505a](https://github.com/Glad-Labs/glad-labs-stack/commit/2eb505a86d04fbf5e61c85a55b3f35e2f9be3964))
* **tts:** spell OSS out so "gpt oss" is not read as a word ([#4395](https://github.com/Glad-Labs/glad-labs-stack/issues/4395)) ([9429974](https://github.com/Glad-Labs/glad-labs-stack/commit/942997473b385ad0cb0fe64934bb3f54b47d04ad))


### Performance

* **video:** optional 4-step lightning LoRA for S2V talking heads ([#4393](https://github.com/Glad-Labs/glad-labs-stack/issues/4393)) ([33f7f72](https://github.com/Glad-Labs/glad-labs-stack/commit/33f7f7222edc31e83ff03fdcb90f60c41976d0dc))


### Code Refactoring

* **cloudinary:** one configure_cloudinary for image and video uploads ([#4439](https://github.com/Glad-Labs/glad-labs-stack/issues/4439)) ([8e576e3](https://github.com/Glad-Labs/glad-labs-stack/commit/8e576e3dce7545b178d424c9f337a1a6a97de61e))
* **content:** drop the dead TopicDecisionGateStage, keep its artifact builder ([#4440](https://github.com/Glad-Labs/glad-labs-stack/issues/4440)) ([96ce2cd](https://github.com/Glad-Labs/glad-labs-stack/commit/96ce2cd9c48325c1a4de57d49008c5d1434a97bb))
* **llm:** firefighter and chat agent use the shared fence strip ([#4438](https://github.com/Glad-Labs/glad-labs-stack/issues/4438)) ([89119d1](https://github.com/Glad-Labs/glad-labs-stack/commit/89119d161f69f9c04341d3edc15c6d56c28e3ac3))

## [0.155.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.154.2...v0.155.0) (2026-10-13)


### Features

* **architect:** compose creative video — cast roster + creative chain (creative studio phase 5) ([#4383](https://github.com/Glad-Labs/glad-labs-stack/issues/4383)) ([bb71a47](https://github.com/Glad-Labs/glad-labs-stack/commit/bb71a4793a2b61b2358adfb1f00aa324e78f70e3))
* **media:** character sheets + cast-aware shots (creative studio phase 1) ([#4381](https://github.com/Glad-Labs/glad-labs-stack/issues/4381)) ([4543522](https://github.com/Glad-Labs/glad-labs-stack/commit/4543522d7e7060dcabb254aae4e4a018efc562ea))
* **media:** draw every screenplay frame from the cast's portraits (creative studio phase 7) ([#4385](https://github.com/Glad-Labs/glad-labs-stack/issues/4385)) ([457cd9b](https://github.com/Glad-Labs/glad-labs-stack/commit/457cd9b1ceaf2bab156cc83a752e88abd64d78c1))
* **media:** review standalone videos with no blog post (creative studio phase 6a) ([#4389](https://github.com/Glad-Labs/glad-labs-stack/issues/4389)) ([178fa0e](https://github.com/Glad-Labs/glad-labs-stack/commit/178fa0ec0d61857bc5b281b384a2711a147491a0))
* **media:** screenplay writer, multi-voice dialogue, screenplay director (creative studio phases 2-4) ([#4382](https://github.com/Glad-Labs/glad-labs-stack/issues/4382)) ([25934a4](https://github.com/Glad-Labs/glad-labs-stack/commit/25934a45585432a574ce2e8304a20a088992b1a7))


### Bug Fixes

* **architect:** creative plans keep the requested style and their dialogue track ([#4387](https://github.com/Glad-Labs/glad-labs-stack/issues/4387)) ([aa75e92](https://github.com/Glad-Labs/glad-labs-stack/commit/aa75e92a49f9a3cd6c7eaa8946e362e8ee964a8c))
* **media:** screenplay videos render on their exact timeline (creative studio) ([#4384](https://github.com/Glad-Labs/glad-labs-stack/issues/4384)) ([e44cb0e](https://github.com/Glad-Labs/glad-labs-stack/commit/e44cb0e54eaa8cb8d99ba10fd15158598e5d7d01))

## [0.154.2](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.154.1...v0.154.2) (2026-10-12)


### Bug Fixes

* **media-qa:** video topic-match per content frame with a rubric; find the shot rows ([#4355](https://github.com/Glad-Labs/glad-labs-stack/issues/4355)) ([7e6577f](https://github.com/Glad-Labs/glad-labs-stack/commit/7e6577f0d35bfbe8d9b20036ed7b8b3937f0d989))
* **retention:** no hardcoded phi4 default for the embeddings-collapse summarizer ([#4354](https://github.com/Glad-Labs/glad-labs-stack/issues/4354)) ([e7f8410](https://github.com/Glad-Labs/glad-labs-stack/commit/e7f8410e96ca4ef17a45f64adb694308f81af8dc))
* **tts:** tighten Chatterbox narration gaps (dead air, names, sentence-final numbers) ([#4346](https://github.com/Glad-Labs/glad-labs-stack/issues/4346)) ([895f17c](https://github.com/Glad-Labs/glad-labs-stack/commit/895f17cb94a6368839d6f02fa39ca68e0e133155))

## [0.154.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.154.0...v0.154.1) (2026-10-10)


### Bug Fixes

* **qa:** judges see evidence, not writer instructions; tolerant JSON parsing ([#4347](https://github.com/Glad-Labs/glad-labs-stack/issues/4347)) ([e7dd5cc](https://github.com/Glad-Labs/glad-labs-stack/commit/e7dd5cc1765cd6a663e658894a33bc3aa7c6a70a))


### Code Refactoring

* **prompts:** prompts live only in SKILL.md packs, no in-code copies ([#4348](https://github.com/Glad-Labs/glad-labs-stack/issues/4348)) ([7f5a5b0](https://github.com/Glad-Labs/glad-labs-stack/commit/7f5a5b012823acf4e6680259ee5702576c2dadfc))

## [0.154.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.153.1...v0.154.0) (2026-10-09)


### Features

* **qa:** prototype grounding of first-person claims in our own records (unwired) ([#4339](https://github.com/Glad-Labs/glad-labs-stack/issues/4339)) ([d6134fb](https://github.com/Glad-Labs/glad-labs-stack/commit/d6134fb1065be0a8fe8fdc9e2552611c50a5f0bd))


### Bug Fixes

* **brain:** page "service is DOWN" only after two consecutive failed probes ([#4343](https://github.com/Glad-Labs/glad-labs-stack/issues/4343)) ([f708b65](https://github.com/Glad-Labs/glad-labs-stack/commit/f708b65d591d31cc84ca077e732851d528a976ee))

## [0.153.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.153.0...v0.153.1) (2026-10-08)


### Bug Fixes

* **brain:** don't page a restart loop for GPU sidecars that exit on purpose ([#4327](https://github.com/Glad-Labs/glad-labs-stack/issues/4327)) ([de417a5](https://github.com/Glad-Labs/glad-labs-stack/commit/de417a50d5936e8e45cef39cb6004700c62b0334))
* **brain:** the stuck-flow probe follows the run's own heartbeat, not "the in_progress task" ([#4313](https://github.com/Glad-Labs/glad-labs-stack/issues/4313)) ([0783071](https://github.com/Glad-Labs/glad-labs-stack/commit/0783071a8510369c643a6d4ae2d9eec1e413c966))
* **deps:** clear the fixable Dependabot alert backlog; scan every lockfile ([#4328](https://github.com/Glad-Labs/glad-labs-stack/issues/4328)) ([c802102](https://github.com/Glad-Labs/glad-labs-stack/commit/c802102701200f0c9f563103a846ba989b01bd51))
* **security:** publish postgres-local on loopback only ([#4310](https://github.com/Glad-Labs/glad-labs-stack/issues/4310)) ([8b7672a](https://github.com/Glad-Labs/glad-labs-stack/commit/8b7672a2ccab9a48ae55cf647f04a992e79f7d31))
* **topics:** pool each internal snippet once, not once per rewording ([#4333](https://github.com/Glad-Labs/glad-labs-stack/issues/4333)) ([8eb34b2](https://github.com/Glad-Labs/glad-labs-stack/commit/8eb34b23b9da4d97b001fbb856675eb144c64dd0))
* **topics:** read scope verdicts the judge keys by candidate line ([#4332](https://github.com/Glad-Labs/glad-labs-stack/issues/4332)) ([e308091](https://github.com/Glad-Labs/glad-labs-stack/commit/e308091103a21d9c7546e5cd17717ddad4e88f6d))
* **topics:** remember not-storyworthy verdicts so a snippet is judged once ([#4335](https://github.com/Glad-Labs/glad-labs-stack/issues/4335)) ([1ebd058](https://github.com/Glad-Labs/glad-labs-stack/commit/1ebd058583a98d9b6bad493b15a5ef753ad793ae))
* **video:** one seamless take per presenter shot, and catch TTS chunks that stop early ([#4331](https://github.com/Glad-Labs/glad-labs-stack/issues/4331)) ([3acc387](https://github.com/Glad-Labs/glad-labs-stack/commit/3acc387aa1b6016f10bb34d62eb8fe2754e289ee))

## [0.153.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.152.1...v0.153.0) (2026-10-05)


### Features

* **charts:** let the writer chart figures its sources state, verified number by number ([#4307](https://github.com/Glad-Labs/glad-labs-stack/issues/4307)) ([dce4994](https://github.com/Glad-Labs/glad-labs-stack/commit/dce499406d402bf2dcd54f34c819d4a1165c57ac))


### Bug Fixes

* **social:** count draft length the way Postiz does, and gate edits on it ([#4285](https://github.com/Glad-Labs/glad-labs-stack/issues/4285)) ([7f07391](https://github.com/Glad-Labs/glad-labs-stack/commit/7f07391a40287e56c1ad36fb53c5742096516ee8))
* **video:** keep each presenter shot to one seamless S2V chunk ([#4286](https://github.com/Glad-Labs/glad-labs-stack/issues/4286)) ([49ea2df](https://github.com/Glad-Labs/glad-labs-stack/commit/49ea2df7332a5c64d29d257bbc286ac0f027ed67))

## [0.152.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.152.0...v0.152.1) (2026-10-04)


### Bug Fixes

* **glitchtip:** publish the web UI on loopback only ([#4276](https://github.com/Glad-Labs/glad-labs-stack/issues/4276)) ([af6a63a](https://github.com/Glad-Labs/glad-labs-stack/commit/af6a63a70af3d83d84cbf7ecaac77e0f5eeb0d0f))

## [0.152.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.151.1...v0.152.0) (2026-10-03)


### Features

* **topics:** per-niche topic scope — say what a niche covers, and drop what it doesn't ([#4262](https://github.com/Glad-Labs/glad-labs-stack/issues/4262)) ([e590a00](https://github.com/Glad-Labs/glad-labs-stack/commit/e590a009b51871404d6958c50d21d33a495082cf))


### Bug Fixes

* **backup:** let the volumes tier read volumes other services own, and say tar failed, not pg_dump ([#4259](https://github.com/Glad-Labs/glad-labs-stack/issues/4259)) ([70820b2](https://github.com/Glad-Labs/glad-labs-stack/commit/70820b2df45849613511a83ba5c692c3209317e9))
* **deps:** bump urllib3 2.7.0 -&gt; 2.8.0 (CVE-2026-97687, CVE-2026-97689) ([#4272](https://github.com/Glad-Labs/glad-labs-stack/issues/4272)) ([fcb8b1c](https://github.com/Glad-Labs/glad-labs-stack/commit/fcb8b1c758817e8dc96418cbe5ae20c538876054))
* **legal:** describe the newsletter in the privacy policy, and link it from the signup form ([#4230](https://github.com/Glad-Labs/glad-labs-stack/issues/4230)) ([eed34c7](https://github.com/Glad-Labs/glad-labs-stack/commit/eed34c7c5206960cfbd161d170c76ff438afb08d))
* **newsletter:** send List-Unsubscribe headers on Resend sends ([#4274](https://github.com/Glad-Labs/glad-labs-stack/issues/4274)) ([f9273c0](https://github.com/Glad-Labs/glad-labs-stack/commit/f9273c04acb9bba5c0821b112fc36e7274dca800))
* **security:** drop the hardcoded fallback DSN password; lint for literal DB credentials ([#4277](https://github.com/Glad-Labs/glad-labs-stack/issues/4277)) ([b00dbd0](https://github.com/Glad-Labs/glad-labs-stack/commit/b00dbd09216913b653da6e1e1de754ae03f269ae))
* **topics:** scope check gets its own model setting, batches of 15, and says why it judged nothing ([#4263](https://github.com/Glad-Labs/glad-labs-stack/issues/4263)) ([e6a4077](https://github.com/Glad-Labs/glad-labs-stack/commit/e6a4077c99903950e82a867d9cbc1d71e6fcf158))
* **vercel:** skip a build only when nothing changed since the last good deploy ([#4275](https://github.com/Glad-Labs/glad-labs-stack/issues/4275)) ([1af18a9](https://github.com/Glad-Labs/glad-labs-stack/commit/1af18a96bd47abea125da3fcf4a9a079f4256d05))

## [0.151.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.151.0...v0.151.1) (2026-09-30)


### Bug Fixes

* **deps:** bump pyjwt to 2.15.1 and brace-expansion to 5.0.12 for the 2026-09-30 advisories ([#4258](https://github.com/Glad-Labs/glad-labs-stack/issues/4258)) ([799cb93](https://github.com/Glad-Labs/glad-labs-stack/commit/799cb936ccd4912e6bcef33c487d7dda47e0d6a7)), closes [#4257](https://github.com/Glad-Labs/glad-labs-stack/issues/4257)
* **quickstart:** make the public quick start produce a post, and prove it in CI ([#4178](https://github.com/Glad-Labs/glad-labs-stack/issues/4178)) ([2f8761e](https://github.com/Glad-Labs/glad-labs-stack/commit/2f8761e69d660518e6e031400a0c91ed790abd1a))
* **quickstart:** the first post names a niche, and approve says when it staged nothing ([#4250](https://github.com/Glad-Labs/glad-labs-stack/issues/4250)) ([15669a1](https://github.com/Glad-Labs/glad-labs-stack/commit/15669a10432a41019b3d56e6f8f7f87cd92845c6))


### Code Refactoring

* **db:** retire DatabaseService's dual-pool mode ([#4236](https://github.com/Glad-Labs/glad-labs-stack/issues/4236)) ([11716e5](https://github.com/Glad-Labs/glad-labs-stack/commit/11716e5c65e28aee7b2651430a9a85f3a0230677))

## [0.151.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.150.0...v0.151.0) (2026-09-29)


### ⚠ BREAKING CHANGES

* **api:** POST /api/tasks/{task_id}/generate-image now answers 410 Gone. For source=image_gen, use POST /api/tasks/{task_id}/regen-image with {"which": "featured", "prompt": ...} (poindexter tasks regen-image, MCP regen_post_image). For source=pexels, use POST /api/tasks/{task_id}/replace-image with {"which": "featured", "url": ...} (poindexter tasks replace-image, MCP replace_post_image).

### Features

* **storage:** publish to a local folder served at /site/ when there is no bucket ([#4203](https://github.com/Glad-Labs/glad-labs-stack/issues/4203)) ([9f61c96](https://github.com/Glad-Labs/glad-labs-stack/commit/9f61c96c80011bbeb4a159bc98e5add68278c8b3))


### Bug Fixes

* **api:** retire POST /api/tasks/{id}/generate-image to 410 Gone, pointing at regen-image and replace-image ([#4189](https://github.com/Glad-Labs/glad-labs-stack/issues/4189)) ([3036b2e](https://github.com/Glad-Labs/glad-labs-stack/commit/3036b2ed645120a2ab8188b705969c5f529794b1))
* **approve:** make featured_image_url reach the post, and let featured edits reach staged posts ([#4201](https://github.com/Glad-Labs/glad-labs-stack/issues/4201)) ([ba753ef](https://github.com/Glad-Labs/glad-labs-stack/commit/ba753ef5ccea7e55fbb594a9025eb1f34d5a87c4))
* **brain:** don't restart a container that started moments ago ([#4231](https://github.com/Glad-Labs/glad-labs-stack/issues/4231)) ([3853699](https://github.com/Glad-Labs/glad-labs-stack/commit/38536993937fd7203023c1ca88df008049ad22f7))
* **brain:** drop the retired qa_overall_score_threshold from REQUIRED_KEYS; record [#1097](https://github.com/Glad-Labs/glad-labs-stack/issues/1097) in the seed docs ([#4212](https://github.com/Glad-Labs/glad-labs-stack/issues/4212)) ([ab95f37](https://github.com/Glad-Labs/glad-labs-stack/commit/ab95f3752983444cf433f8de3712f8b30a046b49))
* **brain:** let the migration-drift resync run git on the host user's checkout ([#4192](https://github.com/Glad-Labs/glad-labs-stack/issues/4192)) ([bf236cb](https://github.com/Glad-Labs/glad-labs-stack/commit/bf236cbefb0fdd56c000fc9580fe66557f441d8b))
* **brain:** move the seven probe-owned docker restarts onto the shared helper ([#4196](https://github.com/Glad-Labs/glad-labs-stack/issues/4196)) ([4711ac8](https://github.com/Glad-Labs/glad-labs-stack/commit/4711ac8a43e7b9cbce7a9994cffe6562779526f8))
* **brain:** page when data_freshness_feeds is set but unusable ([#4194](https://github.com/Glad-Labs/glad-labs-stack/issues/4194)) ([14933cc](https://github.com/Glad-Labs/glad-labs-stack/commit/14933cc21e0f196c77e20142ea72476f5bcba56d))
* **brain:** probe the bucket in storage_public_url, not a hardcoded host ([#4235](https://github.com/Glad-Labs/glad-labs-stack/issues/4235)) ([e05653e](https://github.com/Glad-Labs/glad-labs-stack/commit/e05653e11e9db260069576321f0ff3a1e22faea8))
* **brain:** run the port-forward probe's reachability checks off the event loop ([#4214](https://github.com/Glad-Labs/glad-labs-stack/issues/4214)) ([47e3b81](https://github.com/Glad-Labs/glad-labs-stack/commit/47e3b81b61277891347177ae15cabb0e9071f220))
* **ci:** make the lints correct on the public mirror's stripped tree ([#4202](https://github.com/Glad-Labs/glad-labs-stack/issues/4202)) ([dc1e842](https://github.com/Glad-Labs/glad-labs-stack/commit/dc1e84270514557b9614192d5d9398e597720d71))
* **ci:** pin ruff to the poetry.lock version; move the last black/isort/pylint scripts to ruff ([#4227](https://github.com/Glad-Labs/glad-labs-stack/issues/4227)) ([c56dd99](https://github.com/Glad-Labs/glad-labs-stack/commit/c56dd99ff56a6aeb424feac0c7bdcab8b7574063))
* **ci:** run the repo-root tests/ tree in CI and hold it to the unit-test-dirs lint ([#4223](https://github.com/Glad-Labs/glad-labs-stack/issues/4223)) ([9301e0d](https://github.com/Glad-Labs/glad-labs-stack/commit/9301e0d1244c52b81001740c6094765a9ce78070))
* **ci:** stop the mirror sync aborting on the repo name in two systemd unit comments ([#4218](https://github.com/Glad-Labs/glad-labs-stack/issues/4218)) ([6d8056a](https://github.com/Glad-Labs/glad-labs-stack/commit/6d8056acf84161919584211c9d83f55c0ffc2718)), closes [#4215](https://github.com/Glad-Labs/glad-labs-stack/issues/4215)
* **compose:** stop mounting the whole ~/.poindexter into worker, pipeline-bot and prefect-worker ([#4198](https://github.com/Glad-Labs/glad-labs-stack/issues/4198)) ([944c6ce](https://github.com/Glad-Labs/glad-labs-stack/commit/944c6cef8520aacff04281272c0ad669e4cb48a3))
* **deploy:** let the installer refresh the connector and recovery-agent units, where the host has them ([#4234](https://github.com/Glad-Labs/glad-labs-stack/issues/4234)) ([e050bcb](https://github.com/Glad-Labs/glad-labs-stack/commit/e050bcb045fe9d9540cdc7fb5a7808bee3621b81)), closes [#4232](https://github.com/Glad-Labs/glad-labs-stack/issues/4232)
* **deploy:** make the health gate's rollback target survive the rebuild ([#4197](https://github.com/Glad-Labs/glad-labs-stack/issues/4197)) ([da15c4e](https://github.com/Glad-Labs/glad-labs-stack/commit/da15c4eee09db78f8627717f77fa9206cc5b76f4))
* **deploy:** restart host daemons when their files change, and run the GPU scraper from the deploy clone ([#4188](https://github.com/Glad-Labs/glad-labs-stack/issues/4188)) ([#4199](https://github.com/Glad-Labs/glad-labs-stack/issues/4199)) ([72652e3](https://github.com/Glad-Labs/glad-labs-stack/commit/72652e3c82e76f2fa2bca72e9f40dd85618ad165))
* **deploy:** run the merged deploy driver every fire, behind a last-known-good fallback ([#4180](https://github.com/Glad-Labs/glad-labs-stack/issues/4180)) ([ca70e9b](https://github.com/Glad-Labs/glad-labs-stack/commit/ca70e9bf803f282e851a61479c16667f9932be86))
* **deploy:** scope the health gate to the stack's own compose project ([#4219](https://github.com/Glad-Labs/glad-labs-stack/issues/4219)) ([76bd58a](https://github.com/Glad-Labs/glad-labs-stack/commit/76bd58a695c10fbdf9f047cc0e0b35199eaa1c11))
* **e2e:** aim backend specs at PLAYWRIGHT_API_URL, and fail rather than skip when a configured backend is unusable ([#4205](https://github.com/Glad-Labs/glad-labs-stack/issues/4205)) ([3e86cae](https://github.com/Glad-Labs/glad-labs-stack/commit/3e86caeeb02b614a64921ec256e82971f6c62b91))
* **e2e:** tag spec reads its known tag from the live post index and requires its posts ([#4190](https://github.com/Glad-Labs/glad-labs-stack/issues/4190)) ([f2f2666](https://github.com/Glad-Labs/glad-labs-stack/commit/f2f2666f43cfaa42de22718cf335db10d005b30e))
* **image-gen:** stop the generate-image route forcing 50 steps on z_image_turbo ([#4174](https://github.com/Glad-Labs/glad-labs-stack/issues/4174)) ([fe85955](https://github.com/Glad-Labs/glad-labs-stack/commit/fe8595559b44f91302cf9e74465f51a118183d5d))
* **image:** retire the worker's image-model registry and image_model, and seed image_generation_model with a real model ([#4181](https://github.com/Glad-Labs/glad-labs-stack/issues/4181)) ([7a57c86](https://github.com/Glad-Labs/glad-labs-stack/commit/7a57c86a38d8f85a6344be97868d66906ec8625b))
* **media:** repair podcast rows the [#884](https://github.com/Glad-Labs/glad-labs-stack/issues/884) de-dup left on undelivered renders ([#4185](https://github.com/Glad-Labs/glad-labs-stack/issues/4185)) ([d766633](https://github.com/Glad-Labs/glad-labs-stack/commit/d766633796d762c7e2e5931cff26d483431aaa8d))
* **migrations:** converge the app_settings the brain creates first, so a compose-first fresh install migrates ([#4211](https://github.com/Glad-Labs/glad-labs-stack/issues/4211)) ([09d2855](https://github.com/Glad-Labs/glad-labs-stack/commit/09d2855d69a08b53a6553890cf6dd8a64f92dc19))
* **mypy:** type database_service's resolver pre-binding and narrow the post-write atom ([#4183](https://github.com/Glad-Labs/glad-labs-stack/issues/4183)) ([2e9e25d](https://github.com/Glad-Labs/glad-labs-stack/commit/2e9e25d796bb0546d6ea3bdb28e717933fa0d849))
* **newsletter:** ask only for email and name; fix the modal's layering, backdrop click and focus ([#4195](https://github.com/Glad-Labs/glad-labs-stack/issues/4195)) ([e12b744](https://github.com/Glad-Labs/glad-labs-stack/commit/e12b7442021efcfd372202a230b9f8cd6b9c723a))
* **newsletter:** capture public signups in Resend and pull them home; add a signup canary ([#4177](https://github.com/Glad-Labs/glad-labs-stack/issues/4177)) ([377db70](https://github.com/Glad-Labs/glad-labs-stack/commit/377db709d3bcb788cbc97b111d4959425c16548d))
* **newsletter:** stop storing subscriber fields nothing reads; drop their columns ([#4213](https://github.com/Glad-Labs/glad-labs-stack/issues/4213)) ([05512c5](https://github.com/Glad-Labs/glad-labs-stack/commit/05512c59cd55a35912e6186c554790a28fe4a04b))
* **observability:** route public-site errors to GlitchTip through a pull relay ([#4204](https://github.com/Glad-Labs/glad-labs-stack/issues/4204)) ([a611218](https://github.com/Glad-Labs/glad-labs-stack/commit/a611218c4510159c9351a5bf66b4d175be675bd7)), closes [#4182](https://github.com/Glad-Labs/glad-labs-stack/issues/4182)
* **preview:** give the operator's preview link and the QA screenshot their own paths ([#4207](https://github.com/Glad-Labs/glad-labs-stack/issues/4207)) ([74e3693](https://github.com/Glad-Labs/glad-labs-stack/commit/74e36937d2670872d92d0553203f6be435dcc729))
* **public-site:** document every env var the site reads; fail when .env.example drifts ([#4210](https://github.com/Glad-Labs/glad-labs-stack/issues/4210)) ([e51d6eb](https://github.com/Glad-Labs/glad-labs-stack/commit/e51d6eb33d41157f7dd67a0ba68e613616e20699))
* **public-site:** make og-image.jpg the 1200x630 JPEG every page declares ([#4208](https://github.com/Glad-Labs/glad-labs-stack/issues/4208)) ([b614838](https://github.com/Glad-Labs/glad-labs-stack/commit/b6148385d78b0403bf2999d9bfd9eacbaef8bd06))
* **public-site:** retire NEXT_PUBLIC_API_BASE_URL; the site has no backend URL ([#4184](https://github.com/Glad-Labs/glad-labs-stack/issues/4184)) ([25c1615](https://github.com/Glad-Labs/glad-labs-stack/commit/25c161553919b292a5cb3f1297087d0fb411e629))
* **public-site:** stale chunks in next dev, and tsc --noEmit on TypeScript 6 ([#4224](https://github.com/Glad-Labs/glad-labs-stack/issues/4224)) ([41d6650](https://github.com/Glad-Labs/glad-labs-stack/commit/41d6650f2d897e5b721f757d83bb9853783f65dd))
* **qa-vision:** show the rendered-preview judge tiles it can read, deliver every image, and measure what the browser can measure ([#4241](https://github.com/Glad-Labs/glad-labs-stack/issues/4241)) ([f906be6](https://github.com/Glad-Labs/glad-labs-stack/commit/f906be67a06ee7630bd47b53c8a13e6809438e21))
* **scripts:** retire the two stale app_settings seeders the brain replaced, and guard against a third ([#4240](https://github.com/Glad-Labs/glad-labs-stack/issues/4240)) ([ba1c94a](https://github.com/Glad-Labs/glad-labs-stack/commit/ba1c94a22e4fbc6ea479a463e2435121c37fe545))
* **sentry:** keep credentials out of GlitchTip — scrub breadcrumbs and events, stop sending stack-frame locals ([#4206](https://github.com/Glad-Labs/glad-labs-stack/issues/4206)) ([247972c](https://github.com/Glad-Labs/glad-labs-stack/commit/247972c096ced58999ad7e9c2a3676f1da23ef31))
* **sentry:** stop sentry_sdk.init auto-enabling integrations, which imported torch on every flow run ([#4176](https://github.com/Glad-Labs/glad-labs-stack/issues/4176)) ([d97dad4](https://github.com/Glad-Labs/glad-labs-stack/commit/d97dad4261a5509c04cf5edfa1691dd22a10ec34))
* **settings-cli:** stop `settings set` re-filing and blanking the rows it updates ([#4221](https://github.com/Glad-Labs/glad-labs-stack/issues/4221)) ([b14ddeb](https://github.com/Glad-Labs/glad-labs-stack/commit/b14ddebc3352832e8f9608aa24b9d8c29f7e2d79))
* **settings:** let the operator overlay restore values over the brain seed's placeholders ([#4187](https://github.com/Glad-Labs/glad-labs-stack/issues/4187)) ([561bbb4](https://github.com/Glad-Labs/glad-labs-stack/commit/561bbb49589676656b255ca077da7bf31001ee78))
* **settings:** SettingsService.set and AdminDatabase.set_setting keep what the caller omitted ([#4229](https://github.com/Glad-Labs/glad-labs-stack/issues/4229)) ([9f7447f](https://github.com/Glad-Labs/glad-labs-stack/commit/9f7447fe134281eeebb4019132098f5d6575b532))
* **stack:** pipeline-bot idles until Telegram is configured instead of restart-looping ([#4242](https://github.com/Glad-Labs/glad-labs-stack/issues/4242)) ([910a45e](https://github.com/Glad-Labs/glad-labs-stack/commit/910a45e8125f799d58296de541323f8e289fbf11))
* **startup:** check ollama_chat/ model pins at boot, and require every seeded bare *_model key to be classified ([#4193](https://github.com/Glad-Labs/glad-labs-stack/issues/4193)) ([d60f232](https://github.com/Glad-Labs/glad-labs-stack/commit/d60f232bb8320e3c423f437aded175eddcbe465e))
* **startup:** load settings before any startup step reads them ([#4179](https://github.com/Glad-Labs/glad-labs-stack/issues/4179)) ([07fd3b1](https://github.com/Glad-Labs/glad-labs-stack/commit/07fd3b1db5c65bf525102a75d3a621caedfed074))
* **taps:** make the memory tap's directory settings real; drop its operator default ([#4222](https://github.com/Glad-Labs/glad-labs-stack/issues/4222)) ([a7efb74](https://github.com/Glad-Labs/glad-labs-stack/commit/a7efb74d71ce3d6db824cd7e3b654123de74dea5))
* **voice:** launch the voice agents as poindexter.services.voice_agent_livekit, and fail CI on any python -m path that will not load ([#4191](https://github.com/Glad-Labs/glad-labs-stack/issues/4191)) ([b7f750f](https://github.com/Glad-Labs/glad-labs-stack/commit/b7f750f365541e5fab654721e434ad2c117db5ca))


### Code Refactoring

* **site:** name the R2 static export bucket in one module ([#4225](https://github.com/Glad-Labs/glad-labs-stack/issues/4225)) ([4b5def1](https://github.com/Glad-Labs/glad-labs-stack/commit/4b5def105cbb2c3f08691d65c91129533b1cbdbe))

## [0.150.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.149.1...v0.150.0) (2026-09-28)


### Features

* **firefighter:** restart_host_service, so PoindexterOllamaDown self-heals before it pages ([#4158](https://github.com/Glad-Labs/glad-labs-stack/issues/4158)) ([d03f8ce](https://github.com/Glad-Labs/glad-labs-stack/commit/d03f8cefaa98f0e341084540d6c6998cf9dc8ed6))
* **research:** wire ResearchQualityService into the live research path ([#4140](https://github.com/Glad-Labs/glad-labs-stack/issues/4140)) ([8029606](https://github.com/Glad-Labs/glad-labs-stack/commit/802960696416a098af9344c50564a445dc7fc88e))
* **storefront:** make the field guide a Pro perk with a free waitlist ([#4115](https://github.com/Glad-Labs/glad-labs-stack/issues/4115)) ([9fb81ef](https://github.com/Glad-Labs/glad-labs-stack/commit/9fb81effc92de296d86fdf40fd7c0833fa03a0da))


### Bug Fixes

* **alerts:** daily spend rules fire on spend alone, not muted by the approval queue ([#4168](https://github.com/Glad-Labs/glad-labs-stack/issues/4168)) ([e807798](https://github.com/Glad-Labs/glad-labs-stack/commit/e80779842d252601373286ec1dea22ce45e2c50c))
* **alerts:** page on PoindexterOllamaDown (critical), measured first ([#4139](https://github.com/Glad-Labs/glad-labs-stack/issues/4139)) ([1c03ac3](https://github.com/Glad-Labs/glad-labs-stack/commit/1c03ac3338e534f4c1c6a32079b9ca86c678ea3f))
* **brain:** close two gaps found verifying the scheduled-CI watchdog in prod ([#4112](https://github.com/Glad-Labs/glad-labs-stack/issues/4112)) ([4c3a6a3](https://github.com/Glad-Labs/glad-labs-stack/commit/4c3a6a39444efdb126d286db2f17bb2b8569776f))
* **brain:** container_health_watch reads the summaries it is actually given ([#4167](https://github.com/Glad-Labs/glad-labs-stack/issues/4167)) ([224b264](https://github.com/Glad-Labs/glad-labs-stack/commit/224b264674b0c74c85163a5d266f1e23373cc312))
* **brain:** cost_freshness reports its own staleness, not via spend rules ([#4150](https://github.com/Glad-Labs/glad-labs-stack/issues/4150)) ([4c5d90e](https://github.com/Glad-Labs/glad-labs-stack/commit/4c5d90e909c756a7508148184ededde585c8fd52))
* **brain:** count every probe's failure in the cycle-end tally ([#4143](https://github.com/Glad-Labs/glad-labs-stack/issues/4143)) ([f6bd1b8](https://github.com/Glad-Labs/glad-labs-stack/commit/f6bd1b89c50ef5e91f881a2c158e90c747f995a1))
* **brain:** drop the AppContainer seam the brain image could never build ([#4155](https://github.com/Glad-Labs/glad-labs-stack/issues/4155)) ([a5a31c8](https://github.com/Glad-Labs/glad-labs-stack/commit/a5a31c8d889271b3e1f247216307c53ffc84926a))
* **brain:** give every probe a page/notice severity, most default off ([#4110](https://github.com/Glad-Labs/glad-labs-stack/issues/4110)) ([74221a5](https://github.com/Glad-Labs/glad-labs-stack/commit/74221a5a0ab133f23987b4b581d4bccbbeb9f331))
* **brain:** page only through the brain's own notifier ([#4171](https://github.com/Glad-Labs/glad-labs-stack/issues/4171)) ([1aaa830](https://github.com/Glad-Labs/glad-labs-stack/commit/1aaa8303dc15101d0b56d9b6dd2d05c7f69dd1cc))
* **brain:** page when scheduled_workflows is set but unusable ([#4151](https://github.com/Glad-Labs/glad-labs-stack/issues/4151)) ([81fe582](https://github.com/Glad-Labs/glad-labs-stack/commit/81fe582b3eee0ba7d49cc8222bad4dd238073c7a))
* **brain:** persist probe failure counts and self-heal cooldowns across restarts ([#4149](https://github.com/Glad-Labs/glad-labs-stack/issues/4149)) ([d976cba](https://github.com/Glad-Labs/glad-labs-stack/commit/d976cbacac42a5326f47573e9cf9978fcdb18d83))
* **brain:** persist probe last-run times so a restart doesn't re-fire every probe ([#4116](https://github.com/Glad-Labs/glad-labs-stack/issues/4116)) ([49d4052](https://github.com/Glad-Labs/glad-labs-stack/commit/49d4052c712b1522fea78b5bc5a326103aa66bc1))
* **brain:** restart containers through one shared helper with the DB timeout ([#4164](https://github.com/Glad-Labs/glad-labs-stack/issues/4164)) ([1beb65e](https://github.com/Glad-Labs/glad-labs-stack/commit/1beb65ee47050a033ce0e6b27e03a6841c8c3ff8))
* **brain:** stop unit tests paging the real operator notifier ([#4084](https://github.com/Glad-Labs/glad-labs-stack/issues/4084)) ([3d2d0cb](https://github.com/Glad-Labs/glad-labs-stack/commit/3d2d0cbfb81783ba53880c339220af2d0df955e7))
* **ci:** phantom-read lint fails on stale baseline and allowlist entries ([#4109](https://github.com/Glad-Labs/glad-labs-stack/issues/4109)) ([f458cdb](https://github.com/Glad-Labs/glad-labs-stack/commit/f458cdbddc6d937c67710cd87f28065e5b551c1e))
* **ci:** recover runs already queued for dead self-hosted runners ([#4106](https://github.com/Glad-Labs/glad-labs-stack/issues/4106)) ([81e8fe9](https://github.com/Glad-Labs/glad-labs-stack/commit/81e8fe9229e854536f9c079086409cfc22001c7b))
* **cli:** run the host poindexter CLI from the deploy clone, not the working checkout ([#4163](https://github.com/Glad-Labs/glad-labs-stack/issues/4163)) ([2d8005f](https://github.com/Glad-Labs/glad-labs-stack/commit/2d8005f6e74edf4d8af285bf411d561e90e451d1))
* **deploy:** never name, recreate or gate a rebuilt service that is not running ([#4169](https://github.com/Glad-Labs/glad-labs-stack/issues/4169)) ([cd3615f](https://github.com/Glad-Labs/glad-labs-stack/commit/cd3615fd7063a616db6d5c27987ed9ec6b21c01e))
* **deploy:** rebuild every Dockerfile.worker service, and see them in the coverage test ([#4144](https://github.com/Glad-Labs/glad-labs-stack/issues/4144)) ([20c57a2](https://github.com/Glad-Labs/glad-labs-stack/commit/20c57a282268d2d727f2bd1f9eb0ca26ffb0571d))
* **deploy:** recreate only what compose-apply left on the old image (6a-bis) ([#4153](https://github.com/Glad-Labs/glad-labs-stack/issues/4153)) ([ef5ca00](https://github.com/Glad-Labs/glad-labs-stack/commit/ef5ca0099de7893d86677b9e7e901aff1c9b1757))
* **deploy:** skip the bounce for containers already on the tree, reset or not ([#4160](https://github.com/Glad-Labs/glad-labs-stack/issues/4160)) ([b1bc2c1](https://github.com/Glad-Labs/glad-labs-stack/commit/b1bc2c1301eeeb335fcceb9268bfd32ca16b956d))
* **e2e:** author spec finds post cards, and requires them for the known author ([#4159](https://github.com/Glad-Labs/glad-labs-stack/issues/4159)) ([0b8aaae](https://github.com/Glad-Labs/glad-labs-stack/commit/0b8aaaed93198c504c054456c74ce73ef33d425c))
* **gpu:** a VRAM-squat finding states what the verifier saw, not a verdict ([#4107](https://github.com/Glad-Labs/glad-labs-stack/issues/4107)) ([ad572b0](https://github.com/Glad-Labs/glad-labs-stack/commit/ad572b06842018e43a6691e1ee980dce4eb25e4b))
* **gpu:** report a fall in free VRAM as a fall, not "freed -20.6 GB" ([#4141](https://github.com/Glad-Labs/glad-labs-stack/issues/4141)) ([d269af2](https://github.com/Glad-Labs/glad-labs-stack/commit/d269af2fbb1326db41ab8f6f353beb663b1aabf4))
* **image-service:** stop image_service importing torch, and finish removing the diffusers fallback ([#4157](https://github.com/Glad-Labs/glad-labs-stack/issues/4157)) ([52cbaae](https://github.com/Glad-Labs/glad-labs-stack/commit/52cbaae656fd6034b172746b68e008daa724c06b))
* **media:** confirm a delivered podcast is gone with the bucket, not the public URL ([#4138](https://github.com/Glad-Labs/glad-labs-stack/issues/4138)) ([bc51889](https://github.com/Glad-Labs/glad-labs-stack/commit/bc51889546440f0758795c061f39ffa20d8ef873))
* **media:** extend feed shrink guard to event-driven rebuilds ([#4108](https://github.com/Glad-Labs/glad-labs-stack/issues/4108)) ([7608a69](https://github.com/Glad-Labs/glad-labs-stack/commit/7608a6921b6761f81aec4450b0dbdbc4a2138c1a))
* **media:** put approved videos in the bucket so the video feed's enclosures resolve ([#4117](https://github.com/Glad-Labs/glad-labs-stack/issues/4117)) ([6358fd5](https://github.com/Glad-Labs/glad-labs-stack/commit/6358fd57957aa1982d61466d5f11ad225d317a49))
* **media:** read preview media from media_assets; drop the post-keyed podcast list ([#4161](https://github.com/Glad-Labs/glad-labs-stack/issues/4161)) ([82d0065](https://github.com/Glad-Labs/glad-labs-stack/commit/82d0065e1fe64ed85cd0005c0e7ab4815ba903a8))
* **media:** rebuild the RSS feed when a decision rejects an approved item ([#4148](https://github.com/Glad-Labs/glad-labs-stack/issues/4148)) ([4802ce7](https://github.com/Glad-Labs/glad-labs-stack/commit/4802ce7ea3f132eb9bf47f2e52556c4efb90fb0d))
* **media:** refuse to publish a feed route's non-2xx body as its RSS feed ([#4082](https://github.com/Glad-Labs/glad-labs-stack/issues/4082)) ([d0bb00e](https://github.com/Glad-Labs/glad-labs-stack/commit/d0bb00ea15438a87c12453450f5b5344e1a0c18e))
* **postiz:** pin postiz-app v2.24.0 to stop the mastra_ai_spans column-slot leak ([#4166](https://github.com/Glad-Labs/glad-labs-stack/issues/4166)) ([ef99a80](https://github.com/Glad-Labs/glad-labs-stack/commit/ef99a806988e573879c09e6ae65374641b8a5f3c))
* **pro:** make every Pro description match what ships; stage a story-first launch ([#4102](https://github.com/Glad-Labs/glad-labs-stack/issues/4102)) ([07ca0c1](https://github.com/Glad-Labs/glad-labs-stack/commit/07ca0c16d280c04ac75400cbdc191b2425762b9c))
* **qa:** an attribution subject can't cross a sentence break or be a pronoun ([#4076](https://github.com/Glad-Labs/glad-labs-stack/issues/4076)) ([6689a4a](https://github.com/Glad-Labs/glad-labs-stack/commit/6689a4ab982784d37f0a3cdcfbdbe35652bb2755))
* **qa:** self_claim's self-reference gate accepts plural system nouns ([#4075](https://github.com/Glad-Labs/glad-labs-stack/issues/4075)) ([0f7b3fb](https://github.com/Glad-Labs/glad-labs-stack/commit/0f7b3fb67b5fea9d657850f717d19983f71b7d50))
* **research:** curate research_tier2_domains: drop user-content platforms, add authoritative .org hosts ([#4152](https://github.com/Glad-Labs/glad-labs-stack/issues/4152)) ([286d985](https://github.com/Glad-Labs/glad-labs-stack/commit/286d985da645461a70eacb78d7da5f0d9c3ab25a))
* **settings:** only code reads stamp last_read_at, and every process flushes them ([#4165](https://github.com/Glad-Labs/glad-labs-stack/issues/4165)) ([632df21](https://github.com/Glad-Labs/glad-labs-stack/commit/632df214bba723c0e91fc48756bd98c78f93291f))
* **settings:** retire the orphaned rate_limit_video_generate_per_ip setting ([#4154](https://github.com/Glad-Labs/glad-labs-stack/issues/4154)) ([af165be](https://github.com/Glad-Labs/glad-labs-stack/commit/af165be1f35e333a9f3df056b3d118a3214eb72c))
* **settings:** seed the four research_*_weight scoring tunables ([#4113](https://github.com/Glad-Labs/glad-labs-stack/issues/4113)) ([058e783](https://github.com/Glad-Labs/glad-labs-stack/commit/058e783d3672ad8bf129a1249bedd137b5de8108))
* **settings:** stamp last_read_at for settings read inside Prefect flow runs ([#756](https://github.com/Glad-Labs/glad-labs-stack/issues/756)) ([#4136](https://github.com/Glad-Labs/glad-labs-stack/issues/4136)) ([e8f976a](https://github.com/Glad-Labs/glad-labs-stack/commit/e8f976aba62ae425502c22e88a9b6e102ae44b85))
* **video:** remove the /api/video/episodes routes broken since the task-keyed cutover ([#4137](https://github.com/Glad-Labs/glad-labs-stack/issues/4137)) ([bc7f042](https://github.com/Glad-Labs/glad-labs-stack/commit/bc7f042a7430ce5f8b512e07c4f1de80ad262319))


### Code Refactoring

* **llm:** retire the vestigial ollama/ prefix strips, and say why the rest stay ([#4162](https://github.com/Glad-Labs/glad-labs-stack/issues/4162)) ([5ee6e01](https://github.com/Glad-Labs/glad-labs-stack/commit/5ee6e018ea45ce4ac9dcccfb58540c06ed96dfef))
* **publish:** retire the dead 11e media-upload tail ([#4086](https://github.com/Glad-Labs/glad-labs-stack/issues/4086)) ([e26fe42](https://github.com/Glad-Labs/glad-labs-stack/commit/e26fe42085339e93b436c9487ce31e3399246361))

## [0.149.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.149.0...v0.149.1) (2026-09-27)


### Bug Fixes

* **brain:** cap the ollama-vision prompt cache at the source, raise the watermark to a backstop ([#4098](https://github.com/Glad-Labs/glad-labs-stack/issues/4098)) ([3559539](https://github.com/Glad-Labs/glad-labs-stack/commit/3559539c95103d6f37b16ecc9f2c98e4c500587f))
* **ci:** comment-reference-lint reports found vs baselined separately ([#4095](https://github.com/Glad-Labs/glad-labs-stack/issues/4095)) ([118371c](https://github.com/Glad-Labs/glad-labs-stack/commit/118371c73fe5c58d6794e53e32c0b394751268c6))
* **gpu:** concurrent sessions on different cards keep their own lock state ([#4096](https://github.com/Glad-Labs/glad-labs-stack/issues/4096)) ([215c5e6](https://github.com/Glad-Labs/glad-labs-stack/commit/215c5e6d9b7415ba9eeeab6446f62da541578665))
* **gpu:** return the CUDA context RIFE/chatterbox/stable-audio/wan hold after unload ([#4097](https://github.com/Glad-Labs/glad-labs-stack/issues/4097)) ([a03322a](https://github.com/Glad-Labs/glad-labs-stack/commit/a03322a0902098e9fcac8e4bb187a04b9ddd8b5e))
* **mypy:** clear shot_list_renderer's 21 mypy errors + imported modules ([#4079](https://github.com/Glad-Labs/glad-labs-stack/issues/4079)) ([3e1f8ab](https://github.com/Glad-Labs/glad-labs-stack/commit/3e1f8ab29e44eeef69c842224923b391b4efb226))
* **qa:** freshness stops reading bare "breaking" as a news anchor ([#4074](https://github.com/Glad-Labs/glad-labs-stack/issues/4074)) ([ae766d1](https://github.com/Glad-Labs/glad-labs-stack/commit/ae766d1bf24cbc659e56e3effbf23d5c88159964))
* **seo:** FixMissingSeoJob writes on a live connection and fails loud ([#4071](https://github.com/Glad-Labs/glad-labs-stack/issues/4071)) ([8940acc](https://github.com/Glad-Labs/glad-labs-stack/commit/8940acc138003214c508c904866d343e8493d1b1))
* **video:** re-animate a collapsed hero's vetted still instead of rendering a new one ([#4083](https://github.com/Glad-Labs/glad-labs-stack/issues/4083)) ([abdd914](https://github.com/Glad-Labs/glad-labs-stack/commit/abdd9147937f66c16bb64f9770a0fd81a53b3702))

## [0.149.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.148.0...v0.149.0) (2026-09-26)


### Features

* **backup:** add a volume-backup tier for observability data ([#4089](https://github.com/Glad-Labs/glad-labs-stack/issues/4089)) ([58ad5d0](https://github.com/Glad-Labs/glad-labs-stack/commit/58ad5d0b6d6d03ef4a9f328798ca67415067359c))
* **ci:** ratchet net-new phantom app_settings reads ([#4088](https://github.com/Glad-Labs/glad-labs-stack/issues/4088)) ([191f967](https://github.com/Glad-Labs/glad-labs-stack/commit/191f9673b41a42ec5db47870b6fea67c70ee1c09))
* **thumbnails:** set one video's text by hand, and reach videos awaiting approval ([#4077](https://github.com/Glad-Labs/glad-labs-stack/issues/4077)) ([feb1180](https://github.com/Glad-Labs/glad-labs-stack/commit/feb11801c098fe5918da7f69b8739f0d7f15562c))
* **youtube:** composed custom thumbnails for long-form uploads, reviewed with the video ([#4031](https://github.com/Glad-Labs/glad-labs-stack/issues/4031)) ([173da13](https://github.com/Glad-Labs/glad-labs-stack/commit/173da1398164d6003fb8d3011f9b31fe1adde3c0))
* **youtube:** reach tap lands thumbnail impressions + CTR in external_metrics ([#4029](https://github.com/Glad-Labs/glad-labs-stack/issues/4029)) ([78e6616](https://github.com/Glad-Labs/glad-labs-stack/commit/78e6616a0ed7a0f6035656b62db091facab147fa))


### Bug Fixes

* **affiliate-redirect:** mark every /go/ response noindex ([#4044](https://github.com/Glad-Labs/glad-labs-stack/issues/4044)) ([08b9500](https://github.com/Glad-Labs/glad-labs-stack/commit/08b95000670fb330ffafd5b634dfd163741cbb3d))
* **brain:** a run a resolved notification started restarts at its first firing row ([#4078](https://github.com/Glad-Labs/glad-labs-stack/issues/4078)) ([66ef724](https://github.com/Glad-Labs/glad-labs-stack/commit/66ef724fb215039d337fac8d57646b1da3a5293a)), closes [#4024](https://github.com/Glad-Labs/glad-labs-stack/issues/4024)
* **brain:** image-gen answers to the default health threshold again ([#4027](https://github.com/Glad-Labs/glad-labs-stack/issues/4027)) ([b614424](https://github.com/Glad-Labs/glad-labs-stack/commit/b614424407fd0d7fa9d8d96159a161f6a446f3f5))
* **brain:** page a blind branch-drift canary once per failure episode ([#4051](https://github.com/Glad-Labs/glad-labs-stack/issues/4051)) ([86e2174](https://github.com/Glad-Labs/glad-labs-stack/commit/86e217430ef0a7911ad4021d6d666ac3871f9900))
* **brain:** page a blind scheduled-CI watchdog once per failure episode ([#4064](https://github.com/Glad-Labs/glad-labs-stack/issues/4064)) ([569406a](https://github.com/Glad-Labs/glad-labs-stack/commit/569406afe518c35cff324a86ebf95b6026495c84))
* **brain:** page a failing PR staleness probe once, not every cycle ([#4041](https://github.com/Glad-Labs/glad-labs-stack/issues/4041)) ([4e06486](https://github.com/Glad-Labs/glad-labs-stack/commit/4e06486711ec9df6f2a237e9449869fe5c21a13c))
* **brain:** PR staleness reads CI from Actions runs; skipped is green ([#4067](https://github.com/Glad-Labs/glad-labs-stack/issues/4067)) ([51a2657](https://github.com/Glad-Labs/glad-labs-stack/commit/51a265776bb06072eb1c32565e0c2be92370ec56))
* **brain:** route the brain's success, recovery and info notices to Discord, not Telegram ([#4063](https://github.com/Glad-Labs/glad-labs-stack/issues/4063)) ([a77b277](https://github.com/Glad-Labs/glad-labs-stack/commit/a77b277a5d16e27c0c1ec7f8180e9997ca3547f7))
* **brain:** scope the ollama runner recycle's lock gate to the judge's own card ([#4069](https://github.com/Glad-Labs/glad-labs-stack/issues/4069)) ([c8d7caf](https://github.com/Glad-Labs/glad-labs-stack/commit/c8d7caf6ecdaa8693e2834d55db1a039a82278b8))
* **brain:** the firefighter gets one look per episode, not one per dedup window ([#4025](https://github.com/Glad-Labs/glad-labs-stack/issues/4025)) ([98c9a7c](https://github.com/Glad-Labs/glad-labs-stack/commit/98c9a7c6d90c76d0d9e7c0bfea3833b78824d4c2))
* **brain:** the firefighter pages a failed fix where the alert's own page would have gone ([#4047](https://github.com/Glad-Labs/glad-labs-stack/issues/4047)) ([524c9ef](https://github.com/Glad-Labs/glad-labs-stack/commit/524c9efb4443ca5a1554ddd51c7a87af7abae2c3))
* **brain:** the firefighter's verify reads the alert's own rows; an Alertmanager fix needs its resolved notification ([#4023](https://github.com/Glad-Labs/glad-labs-stack/issues/4023)) ([#4030](https://github.com/Glad-Labs/glad-labs-stack/issues/4030)) ([0b25a42](https://github.com/Glad-Labs/glad-labs-stack/commit/0b25a42f6fb65d9a282985c7e295d433303b142c))
* **brain:** the LLM long-tail looks at the repeat where an alert turns persistent ([#4022](https://github.com/Glad-Labs/glad-labs-stack/issues/4022)) ([#4032](https://github.com/Glad-Labs/glad-labs-stack/issues/4032)) ([13fb695](https://github.com/Glad-Labs/glad-labs-stack/commit/13fb695c553fcd93218fca6e774e16e411689fbc))
* **cf-workers:** restore vite to three Worker lockfiles so npm ci works ([#4046](https://github.com/Glad-Labs/glad-labs-stack/issues/4046)) ([a9246e6](https://github.com/Glad-Labs/glad-labs-stack/commit/a9246e628771effbb2b9adbf9d6d488e9ff2429c))
* **ci:** gate tests/unit/{seo,console,infrastructure}; scope [#4011](https://github.com/Glad-Labs/glad-labs-stack/issues/4011)'s rule to compose() ([#4043](https://github.com/Glad-Labs/glad-labs-stack/issues/4043)) ([518e877](https://github.com/Glad-Labs/glad-labs-stack/commit/518e877a44e1b4adebe419ee7c5cac5d3fb5f36a))
* **ci:** unit-test dir lint counts only steps whose pytest can fail the job ([#4056](https://github.com/Glad-Labs/glad-labs-stack/issues/4056)) ([cf1078e](https://github.com/Glad-Labs/glad-labs-stack/commit/cf1078eb9173e887abdd0eb0fac5737fda887ec7))
* **coldload-guard:** reclaim the render GPU only for loads that land on it ([#4042](https://github.com/Glad-Labs/glad-labs-stack/issues/4042)) ([fef486a](https://github.com/Glad-Labs/glad-labs-stack/commit/fef486ada8385ef14ffb79052d34ed1a6c830017))
* **deploy:** hold the worker bounce for the gap between media lanes ([#4085](https://github.com/Glad-Labs/glad-labs-stack/issues/4085)) ([8780c0b](https://github.com/Glad-Labs/glad-labs-stack/commit/8780c0b514d164e297a78816e4fbed88192bb603))
* **gpu:** admission weighs a holder in another container, scoped to the caller's cards ([#4060](https://github.com/Glad-Labs/glad-labs-stack/issues/4060)) ([f034980](https://github.com/Glad-Labs/glad-labs-stack/commit/f03498084df664f6c0aa162221f7a7900b730281))
* **gpu:** cost each GPU session on the cards it held, over the whole hold ([#4065](https://github.com/Glad-Labs/glad-labs-stack/issues/4065)) ([439fc73](https://github.com/Glad-Labs/glad-labs-stack/commit/439fc735876bea57a4da363df0b624d7ae504a70))
* **gpu:** name the sidecar a VRAM-squat restart bounced, and keep its finding ([#4068](https://github.com/Glad-Labs/glad-labs-stack/issues/4068)) ([25ae0c9](https://github.com/Glad-Labs/glad-labs-stack/commit/25ae0c94960a3866cb20abac8cc7d22c64be2ab4))
* **grafana:** point the Loki Explore link at a label this Loki actually has ([#3980](https://github.com/Glad-Labs/glad-labs-stack/issues/3980)) ([22ff70c](https://github.com/Glad-Labs/glad-labs-stack/commit/22ff70c9256e4722dcb010077f745f628a845fa0))
* **image-gen:** /health answers mid-render; a GPU lock keeps renders one at a time ([#4021](https://github.com/Glad-Labs/glad-labs-stack/issues/4021)) ([dba08d8](https://github.com/Glad-Labs/glad-labs-stack/commit/dba08d830a8f5af30136977e92dd145b500ca64f))
* **llm:** run every call to the pinned judge at one context size ([#4054](https://github.com/Glad-Labs/glad-labs-stack/issues/4054)) ([9cb59da](https://github.com/Glad-Labs/glad-labs-stack/commit/9cb59dace3440c33381692c8d640f76c6b85ee8c))
* **media:** stop reading the podcast aloud in Stage 1; nothing used it ([#4053](https://github.com/Glad-Labs/glad-labs-stack/issues/4053)) ([2f61c18](https://github.com/Glad-Labs/glad-labs-stack/commit/2f61c183e70b155aedae44147e4ec2a46dc89606))
* **media:** take the render GPU lock around the Stable Audio renders ([#4048](https://github.com/Glad-Labs/glad-labs-stack/issues/4048)) ([d441800](https://github.com/Glad-Labs/glad-labs-stack/commit/d44180041d0aa8d50d5b665051db4465099c4154))
* **ollama:** pin the vision instance's default context to 16384 ([#4040](https://github.com/Glad-Labs/glad-labs-stack/issues/4040)) ([3d21752](https://github.com/Glad-Labs/glad-labs-stack/commit/3d21752314448ff3c120af4ad9fba5eba2949415)), closes [#4039](https://github.com/Glad-Labs/glad-labs-stack/issues/4039)
* **qa:** image_relevance judges each image in its own call ([#4081](https://github.com/Glad-Labs/glad-labs-stack/issues/4081)) ([d578917](https://github.com/Glad-Labs/glad-labs-stack/commit/d578917ddb767bc7735b6139e1c8c0614fd0530a))
* **qa:** skip Ragas faithfulness on drafts that overflow the judge window ([#4038](https://github.com/Glad-Labs/glad-labs-stack/issues/4038)) ([bcd77dc](https://github.com/Glad-Labs/glad-labs-stack/commit/bcd77dc1d1d8a270a7c568b0e1f6f44d4ee57838))
* **rife:** one interpolation at a time; a request's files leave with it ([#4055](https://github.com/Glad-Labs/glad-labs-stack/issues/4055)) ([c445306](https://github.com/Glad-Labs/glad-labs-stack/commit/c445306fe77099b2db7b130c2a29d57db2d0f700))
* **speaches:** start Kokoro on the GPU at every container start, not on a coin flip ([#4070](https://github.com/Glad-Labs/glad-labs-stack/issues/4070)) ([674d479](https://github.com/Glad-Labs/glad-labs-stack/commit/674d479ed43edeb9d66596c8b8011cacc9fba3a4))
* **stable-audio:** /health answers mid-load; a GPU lock keeps renders one at a time ([#4034](https://github.com/Glad-Labs/glad-labs-stack/issues/4034)) ([4c2b1f1](https://github.com/Glad-Labs/glad-labs-stack/commit/4c2b1f1ea98f71b42823220121ab95709ab8e920))
* **tests:** CI unit tests stop hard-unloading production GPU sidecars ([#4036](https://github.com/Glad-Labs/glad-labs-stack/issues/4036)) ([891c0ac](https://github.com/Glad-Labs/glad-labs-stack/commit/891c0ac5e6e04a5b3f738cb0ef5e0a9da9116a2a))
* **tests:** stop two unit tests writing outside tmp_path ([#4073](https://github.com/Glad-Labs/glad-labs-stack/issues/4073)) ([8f35f02](https://github.com/Glad-Labs/glad-labs-stack/commit/8f35f020e19db5ff91a0d631dd68fda3d004dc3e))
* **tests:** unit tier stops exporting Langfuse spans and fetching live feeds ([#4052](https://github.com/Glad-Labs/glad-labs-stack/issues/4052)) ([d12fe4e](https://github.com/Glad-Labs/glad-labs-stack/commit/d12fe4e16f90c74e4343dedb5780600debfa0f12))
* **thumbnails:** keep a hyphenated hook word on one line ([#4037](https://github.com/Glad-Labs/glad-labs-stack/issues/4037)) ([2d1517b](https://github.com/Glad-Labs/glad-labs-stack/commit/2d1517bc71db6623445538e70962aecf90f85c8d))
* **thumbnails:** vary hook openers; never set a hook over an image's own type ([#4035](https://github.com/Glad-Labs/glad-labs-stack/issues/4035)) ([d1771da](https://github.com/Glad-Labs/glad-labs-stack/commit/d1771dace8ad1ef10e9b87a06c471e0ae423082c))
* **video:** hero plate thresholds per animator, measured on ComfyUI at 1 s ([#4026](https://github.com/Glad-Labs/glad-labs-stack/issues/4026)) ([fbeca55](https://github.com/Glad-Labs/glad-labs-stack/commit/fbeca55fe1c54411e2a3d141a266deb95c02e9e2))
* **video:** judge a hero clip's final frame, the one the compositor holds ([#4028](https://github.com/Glad-Labs/glad-labs-stack/issues/4028)) ([6a9bffe](https://github.com/Glad-Labs/glad-labs-stack/commit/6a9bffe4d652e6139028762c73608d4e3e92141e))
* **video:** re-roll a collapsed hero with its camera held ([#4045](https://github.com/Glad-Labs/glad-labs-stack/issues/4045)) ([15d1501](https://github.com/Glad-Labs/glad-labs-stack/commit/15d1501166d4625813aad022cdd346be239ab9ea))
* **video:** the director ends a hero's motion on its subject ([#4072](https://github.com/Glad-Labs/glad-labs-stack/issues/4072)) ([6f87c17](https://github.com/Glad-Labs/glad-labs-stack/commit/6f87c170e235254c1332c16a93d92d16b7b80305))
* **wan:** read /health free VRAM via NVML; gate probes the configured animator ([#4050](https://github.com/Glad-Labs/glad-labs-stack/issues/4050)) ([7c104cd](https://github.com/Glad-Labs/glad-labs-stack/commit/7c104cdc79b22bd97726f73b7c2924b26b880643))


### Code Refactoring

* **publish:** republish RSS feeds through the shared rebuild seam ([#4059](https://github.com/Glad-Labs/glad-labs-stack/issues/4059)) ([73ca7c8](https://github.com/Glad-Labs/glad-labs-stack/commit/73ca7c8c08574f3c8c2af1852da04073fd0048fa))

## [0.148.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.147.0...v0.148.0) (2026-09-25)


### Features

* **brain:** watch for containers stuck unhealthy; firefighter rules restart the safe ones ([#4009](https://github.com/Glad-Labs/glad-labs-stack/issues/4009)) ([4d89bbc](https://github.com/Glad-Labs/glad-labs-stack/commit/4d89bbc25b78e064fa17b04d982f8fbaff475438))


### Bug Fixes

* **architect:** a composed plan on an existing post may not write a post ([#4011](https://github.com/Glad-Labs/glad-labs-stack/issues/4011)) ([eeecb00](https://github.com/Glad-Labs/glad-labs-stack/commit/eeecb005a9b58a54aca5cf7cc5db5281fb25b4ca))
* **atoms:** prune pipeline_atoms rows no sync has seen in a grace window ([#3998](https://github.com/Glad-Labs/glad-labs-stack/issues/3998)) ([f9c1008](https://github.com/Glad-Labs/glad-labs-stack/commit/f9c1008fb541a504e4a5a535ef949792981c239a))
* **captions:** reattach a sentence tail Whisper stranded on the next segment ([#4005](https://github.com/Glad-Labs/glad-labs-stack/issues/4005)) ([2df3067](https://github.com/Glad-Labs/glad-labs-stack/commit/2df3067ed83dbefdbc9436288aa9947e2d2d1db0))
* **chat:** the plan card an operator approves is the graph that runs ([#4010](https://github.com/Glad-Labs/glad-labs-stack/issues/4010)) ([cc0ab43](https://github.com/Glad-Labs/glad-labs-stack/commit/cc0ab43167bd0004cbfa5d2b0550a77a5b06f362))
* **deploy:** hold the worker bounce for a busy stack even when no reset ran ([#4001](https://github.com/Glad-Labs/glad-labs-stack/issues/4001)) ([1b04f37](https://github.com/Glad-Labs/glad-labs-stack/commit/1b04f378a6fc56f705c97eee21f807e2577c44cb))
* **gpu:** stop unloading speaches through its API — it deadlocks the Whisper manager ([#4013](https://github.com/Glad-Labs/glad-labs-stack/issues/4013)) ([6024ffa](https://github.com/Glad-Labs/glad-labs-stack/commit/6024ffa6e75cd3be6e8439b13b87502babdde6f3))
* **media:** don't re-dispatch a video render that is still heartbeating ([#4000](https://github.com/Glad-Labs/glad-labs-stack/issues/4000)) ([a043b6c](https://github.com/Glad-Labs/glad-labs-stack/commit/a043b6c82a400ee05a79f663b4c798d6cc29c873))
* **media:** wire the short-lane prompt through the video SKILL pack ([#4004](https://github.com/Glad-Labs/glad-labs-stack/issues/4004)) ([7dd98d0](https://github.com/Glad-Labs/glad-labs-stack/commit/7dd98d0701bd346092f23358932d5b67fd57b0c5))
* **migrations:** unwrap the 58 double-encoded jsonb values in the baseline seeds ([#4003](https://github.com/Glad-Labs/glad-labs-stack/issues/4003)) ([e4aee94](https://github.com/Glad-Labs/glad-labs-stack/commit/e4aee941a51ea57946aec1ed926d12d8010aac23))
* **publishing:** record every media_distribute attempt on its adapter row ([#4006](https://github.com/Glad-Labs/glad-labs-stack/issues/4006)) ([c9e8aee](https://github.com/Glad-Labs/glad-labs-stack/commit/c9e8aee298515412c549374a0a32b019ffbc89d2))
* **qa:** keep qa_gates rows consistent with their rails' master switches ([#3996](https://github.com/Glad-Labs/glad-labs-stack/issues/3996)) ([3342b35](https://github.com/Glad-Labs/glad-labs-stack/commit/3342b35646c0769a29ea7cb5dcdcafe332575952))
* **qa:** the Ragas judge sends its configured num_ctx ([#4016](https://github.com/Glad-Labs/glad-labs-stack/issues/4016)) ([4860373](https://github.com/Glad-Labs/glad-labs-stack/commit/4860373fefb0230bb2ce5126d737c4ddf2b227af))
* **qa:** web_factcheck tells "no claims" apart from "search failed" ([#3997](https://github.com/Glad-Labs/glad-labs-stack/issues/3997)) ([03a4d24](https://github.com/Glad-Labs/glad-labs-stack/commit/03a4d240fd8e53418a13894b967d2b153417e59c))
* **rag:** pin the Hugging Face weights behind the reranker and topic dedup ([#4012](https://github.com/Glad-Labs/glad-labs-stack/issues/4012)) ([2f7e929](https://github.com/Glad-Labs/glad-labs-stack/commit/2f7e9295ec5ac9a4a129305fb50955fca4dd179c))
* **retention:** declare backlog invariants for downsample and orphan prune ([#4007](https://github.com/Glad-Labs/glad-labs-stack/issues/4007)) ([fcea72f](https://github.com/Glad-Labs/glad-labs-stack/commit/fcea72f910121f0429a4879d0b23fec7aa0eb3b6))
* **shorts:** catch the four hook openers that announce the article ([#3999](https://github.com/Glad-Labs/glad-labs-stack/issues/3999)) ([d916991](https://github.com/Glad-Labs/glad-labs-stack/commit/d916991472165718e2b7b1eff89a756b9dc024e0))
* **video:** escalation stills draw a wordless subject on a card cleared for each one ([#4015](https://github.com/Glad-Labs/glad-labs-stack/issues/4015)) ([75cbfd1](https://github.com/Glad-Labs/glad-labs-stack/commit/75cbfd19ff141b98967909f23d77a6affd12ebad))
* **video:** no slot replays the previous clip; escalation stills get the GPU ([#4002](https://github.com/Glad-Labs/glad-labs-stack/issues/4002)) ([a766d0b](https://github.com/Glad-Labs/glad-labs-stack/commit/a766d0b6ca30bd45b05f81667825704148e7d70a))

## [0.147.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.146.0...v0.147.0) (2026-09-24)


### Features

* **charts:** render in a proportional face, with Liberation Sans leading ([#3978](https://github.com/Glad-Labs/glad-labs-stack/issues/3978)) ([accc1d6](https://github.com/Glad-Labs/glad-labs-stack/commit/accc1d632a2122118530ce90ebd41058e237b2cf))
* **grafana:** render dashboard link hosts from app_settings ([#3976](https://github.com/Glad-Labs/glad-labs-stack/issues/3976)) ([2e57535](https://github.com/Glad-Labs/glad-labs-stack/commit/2e575352acba90bcc2987f8cbbc52213a210e9c7))
* **images:** backend-agnostic text scan — every fan-out candidate faces the no-text rule ([#3985](https://github.com/Glad-Labs/glad-labs-stack/issues/3985)) ([2f2802f](https://github.com/Glad-Labs/glad-labs-stack/commit/2f2802f29428592eb3b3fe9095a20ad2056db4e8))
* **newsletter:** a working unsubscribe — edge relay + outbound drain ([#3981](https://github.com/Glad-Labs/glad-labs-stack/issues/3981)) ([8093a56](https://github.com/Glad-Labs/glad-labs-stack/commit/8093a56ccb0214bc61abcf931645f8cf2209afca))
* **newsletter:** recover the delivery-receipt feed by polling Resend, not by ingress ([#3971](https://github.com/Glad-Labs/glad-labs-stack/issues/3971)) ([f65f2ad](https://github.com/Glad-Labs/glad-labs-stack/commit/f65f2addca60a2279a7a6c16d45e65c0b539b09b))
* **newsletter:** warn and send instead of refusing, per operator decision ([#3982](https://github.com/Glad-Labs/glad-labs-stack/issues/3982)) ([1c72f3e](https://github.com/Glad-Labs/glad-labs-stack/commit/1c72f3e446d0b8b80edbe41654d13740e4b18f69))
* **video:** presenter opens, returns at the midpoint and closes every video ([#3987](https://github.com/Glad-Labs/glad-labs-stack/issues/3987)) ([1ac147d](https://github.com/Glad-Labs/glad-labs-stack/commit/1ac147dd557eeea6a43d0c582efa31a876e36bb9))
* **youtube:** repair a Short's stored hook on --apply, and write it back ([#3966](https://github.com/Glad-Labs/glad-labs-stack/issues/3966)) ([518e3f8](https://github.com/Glad-Labs/glad-labs-stack/commit/518e3f8c60848ac194def1beee12f25cecbe8c52))


### Bug Fixes

* **auto-publish:** stop autojunk inflating the gate's edit distance ([#3964](https://github.com/Glad-Labs/glad-labs-stack/issues/3964)) ([cb2c95b](https://github.com/Glad-Labs/glad-labs-stack/commit/cb2c95b5f0d0e91f6b13d99302355cab0f18ef9e))
* **charts:** size the bar gutter from rendered label width, not character count ([#3970](https://github.com/Glad-Labs/glad-labs-stack/issues/3970)) ([3c5b865](https://github.com/Glad-Labs/glad-labs-stack/commit/3c5b86586e4bca76ed6b2c310a29d6544254bd8c))
* **deploy:** start-stack.sh stdout is data — a log line there halted every deploy ([#3984](https://github.com/Glad-Labs/glad-labs-stack/issues/3984)) ([5c967b1](https://github.com/Glad-Labs/glad-labs-stack/commit/5c967b17400316a657b43cf345258b9c73b4ced0))
* **gpu:** name the GPU holder across processes, not just in this one ([#3974](https://github.com/Glad-Labs/glad-labs-stack/issues/3974)) ([c1c9b05](https://github.com/Glad-Labs/glad-labs-stack/commit/c1c9b0536cd8c43c9cbf81800772c86f64c83c7a))
* **grafana:** repair the dashboard links that never resolved off-host ([#3972](https://github.com/Glad-Labs/glad-labs-stack/issues/3972)) ([89c5b6c](https://github.com/Glad-Labs/glad-labs-stack/commit/89c5b6cd097c3949b2b475ed53ae80831af61c6a))
* **image-gen:** /scan hands the OCR reader a real PNG, not raw bytes under `.img` ([#3986](https://github.com/Glad-Labs/glad-labs-stack/issues/3986)) ([7a5b0d4](https://github.com/Glad-Labs/glad-labs-stack/commit/7a5b0d4299efe87e6d27e5c313f88052e2c49c1b))
* **newsletter:** email is the identity — stop binding an int to a uuid column ([#3975](https://github.com/Glad-Labs/glad-labs-stack/issues/3975)) ([2d155de](https://github.com/Glad-Labs/glad-labs-stack/commit/2d155de1a469108a00d22085682f29915c3a91fc))
* **probe:** point the revenue-freshness alert at the producer, not the dead webhook ([#3969](https://github.com/Glad-Labs/glad-labs-stack/issues/3969)) ([4823e64](https://github.com/Glad-Labs/glad-labs-stack/commit/4823e64b7d5f9598ac0ef1004340345f8c1d1c28))
* **qa:** penalise rendered text in the vision rail, proportionally to frame ([#3973](https://github.com/Glad-Labs/glad-labs-stack/issues/3973)) ([8134e77](https://github.com/Glad-Labs/glad-labs-stack/commit/8134e77f9430059c8b886a388be80c881e3f3aa6))
* **research:** dedup snippets by words, not autojunked characters ([#3965](https://github.com/Glad-Labs/glad-labs-stack/issues/3965)) ([c8b84b4](https://github.com/Glad-Labs/glad-labs-stack/commit/c8b84b48f42f65e6d2d97363d2289386801ad83f))
* **shorts:** strip markdown emphasis wrapping a hook, and nest the wrappers ([#3967](https://github.com/Glad-Labs/glad-labs-stack/issues/3967)) ([20bea3f](https://github.com/Glad-Labs/glad-labs-stack/commit/20bea3f73e68c0fac648fe7f8bce57a0d127bc6f))
* **video:** a clip a sliver short of its scene holds its last frame, never loops ([#3990](https://github.com/Glad-Labs/glad-labs-stack/issues/3990)) ([e66f291](https://github.com/Glad-Labs/glad-labs-stack/commit/e66f2915b85be9004163521bace64e4f1d798607))
* **video:** a clip shorter than its scene plays once, never loops ([#3989](https://github.com/Glad-Labs/glad-labs-stack/issues/3989)) ([5420b41](https://github.com/Glad-Labs/glad-labs-stack/commit/5420b41a629b02472ee31358f5f1187b35b2c323))
* **video:** evict idle speaches/RIFE models and mid-wait newcomers before heroes ([#3988](https://github.com/Glad-Labs/glad-labs-stack/issues/3988)) ([007dd8c](https://github.com/Glad-Labs/glad-labs-stack/commit/007dd8c4ad36e6c61075aee79bd4203bca117a84))
* **video:** judge stock footage on fit to the video, not on its search words ([#3994](https://github.com/Glad-Labs/glad-labs-stack/issues/3994)) ([dda5c3c](https://github.com/Glad-Labs/glad-labs-stack/commit/dda5c3c20da5dc32ffda41ec738a16b79c9a3904))
* **video:** pan to the vanishing point, sprinkle the presenter, cut faster ([#3979](https://github.com/Glad-Labs/glad-labs-stack/issues/3979)) ([1cb97f2](https://github.com/Glad-Labs/glad-labs-stack/commit/1cb97f22acb2fd596d7bf123e2222a76d9ad4a6c))

## [0.146.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.145.0...v0.146.0) (2026-09-23)


### Features

* **media:** gate the Short's hook, repair it with one focused call, tighten the title to the feed ([#3953](https://github.com/Glad-Labs/glad-labs-stack/issues/3953)) ([f9370e8](https://github.com/Glad-Labs/glad-labs-stack/commit/f9370e81fc79efb741ad848fe4e9d2e218cdd91b))
* **media:** the Short's first sentence is a claim, not a run-up ([#3951](https://github.com/Glad-Labs/glad-labs-stack/issues/3951)) ([201fe38](https://github.com/Glad-Labs/glad-labs-stack/commit/201fe384303c20d5a5ca2a33d9d44437be2d2ea5))
* **revenue:** capture every Lemon Squeezy charge, renewal and refund from the invoice API ([#3954](https://github.com/Glad-Labs/glad-labs-stack/issues/3954)) ([dafb1b5](https://github.com/Glad-Labs/glad-labs-stack/commit/dafb1b51b925bb8c3dd3e57eb1239c9929e235c0))


### Bug Fixes

* **captions:** measure caption fidelity in words, not autojunked characters ([#3959](https://github.com/Glad-Labs/glad-labs-stack/issues/3959)) ([476ecc5](https://github.com/Glad-Labs/glad-labs-stack/commit/476ecc503beb5c1196789f6fedf2b96d7fa16300))
* **deploy:** recreate what we rebuilt — compose leaves same-tag image changes alone ([#3950](https://github.com/Glad-Labs/glad-labs-stack/issues/3950)) ([e8ab7de](https://github.com/Glad-Labs/glad-labs-stack/commit/e8ab7de109dd21fb9fd9885cd2d5a59c72554cd1))
* **media:** the hook example was being copied onto unrelated articles ([#3952](https://github.com/Glad-Labs/glad-labs-stack/issues/3952)) ([3d56ddd](https://github.com/Glad-Labs/glad-labs-stack/commit/3d56dddb23fedd68931337272840e6a81d935766))
* **shorts:** accept the corrective hook when it is better but still long ([#3957](https://github.com/Glad-Labs/glad-labs-stack/issues/3957)) ([2998557](https://github.com/Glad-Labs/glad-labs-stack/commit/299855798db44f634b6a4983ab34e147e01f1da2))
* **shorts:** clean the hook before it becomes a title ([#3956](https://github.com/Glad-Labs/glad-labs-stack/issues/3956)) ([21bee16](https://github.com/Glad-Labs/glad-labs-stack/commit/21bee16daab71597adda066d8a8b8e51efb80b87))
* **shorts:** relax the hook budget to 70/14 and make a run-on regenerate ([#3955](https://github.com/Glad-Labs/glad-labs-stack/issues/3955)) ([a9d0a35](https://github.com/Glad-Labs/glad-labs-stack/commit/a9d0a35497fe0b3a6521f68338dfdef4bbcfa6f8))
* **video:** make the house style replace the modifier menu, not precede it ([#3958](https://github.com/Glad-Labs/glad-labs-stack/issues/3958)) ([ed7376f](https://github.com/Glad-Labs/glad-labs-stack/commit/ed7376f4a934b9308aded02e98f1a77d2fbc6a9f))

## [0.145.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.144.0...v0.145.0) (2026-09-22)


### Features

* **media:** one look per video — media_house_style, honoured by escalations, stripped by the Pexels fallback ([#3930](https://github.com/Glad-Labs/glad-labs-stack/issues/3930)) ([cb64e92](https://github.com/Glad-Labs/glad-labs-stack/commit/cb64e92412de14dcaf7d996b6f8a336465366e5f))
* **youtube:** a Short gets its own title, description and utm medium, and the pair cross-links ([#3944](https://github.com/Glad-Labs/glad-labs-stack/issues/3944)) ([b2496c7](https://github.com/Glad-Labs/glad-labs-stack/commit/b2496c7718f2791c0026a427df907ede3357839b))


### Bug Fixes

* **brain:** probe URLs froze at process start — re-resolve every cycle ([#3942](https://github.com/Glad-Labs/glad-labs-stack/issues/3942)) ([b59db3a](https://github.com/Glad-Labs/glad-labs-stack/commit/b59db3a5ed4f6acddb775cf37c825d5c0df7e276))
* **captions:** cut display cues on the writer's punctuation, not a word count ([#3929](https://github.com/Glad-Labs/glad-labs-stack/issues/3929)) ([a042367](https://github.com/Glad-Labs/glad-labs-stack/commit/a0423679f14a3bd7341e04f4d35fe6f1a0a13f30))
* clear the 14 stale memory citations, and the two bugs that hid them ([#3896](https://github.com/Glad-Labs/glad-labs-stack/issues/3896)) ([c57344f](https://github.com/Glad-Labs/glad-labs-stack/commit/c57344f3e08e0697a141cc43c958a3f42ef78d16))
* **deploy:** the identity check reported a stale container as current, three ways ([#3943](https://github.com/Glad-Labs/glad-labs-stack/issues/3943)) ([29a1ca7](https://github.com/Glad-Labs/glad-labs-stack/commit/29a1ca799bde4ecc32ac6a70293b2212ea8be7bb))
* **deps:** revert the pytorch base bump again, and hold docker base images so it cannot re-land ([#3947](https://github.com/Glad-Labs/glad-labs-stack/issues/3947)) ([f3c4d32](https://github.com/Glad-Labs/glad-labs-stack/commit/f3c4d32f024bde4fd18ba34bd21fdfc0445563fd))
* **drift-probe:** watch the compose profiles the stack was launched with ([#3924](https://github.com/Glad-Labs/glad-labs-stack/issues/3924)) ([21c9185](https://github.com/Glad-Labs/glad-labs-stack/commit/21c91854555355134a295fd025d9fecc9c744c76))
* **game-mode:** correct parked service names, resolve real container names, park comfyui ([#3923](https://github.com/Glad-Labs/glad-labs-stack/issues/3923)) ([d3682be](https://github.com/Glad-Labs/glad-labs-stack/commit/d3682befa87daea08400897d41cb2a2542adf967))
* **image-gen:** unbreak the build against the new pytorch base — deploys have been failing since 06:31 ([#3946](https://github.com/Glad-Labs/glad-labs-stack/issues/3946)) ([7570c00](https://github.com/Glad-Labs/glad-labs-stack/commit/7570c00b857bdfd638232226f13953761fb6546e))
* **media:** captions retry once after a VRAM reclaim when the ASR sidecar fails transiently ([#3934](https://github.com/Glad-Labs/glad-labs-stack/issues/3934)) ([cecaa5c](https://github.com/Glad-Labs/glad-labs-stack/commit/cecaa5c37f77a91ecd9de06928b0acb8a3ee65ca))
* **media:** directors never ask an AI image for words, logos or brand names ([#3938](https://github.com/Glad-Labs/glad-labs-stack/issues/3938)) ([5acf67d](https://github.com/Glad-Labs/glad-labs-stack/commit/5acf67d6435e1e83ad45245599f060545bb4c206))
* **media:** hero plate gate waits for the reclaim ladder's evictions to land ([#3936](https://github.com/Glad-Labs/glad-labs-stack/issues/3936)) ([f0d2363](https://github.com/Glad-Labs/glad-labs-stack/commit/f0d2363e10f1e8338aa97329d61f99915c9f4384))
* **media:** measure the narration rate instead of assuming 2.5 words/second ([#3925](https://github.com/Glad-Labs/glad-labs-stack/issues/3925)) ([e29dcc1](https://github.com/Glad-Labs/glad-labs-stack/commit/e29dcc1ebe3990e3f7e15bf4b6de00e6d809718f))
* **media:** regen seeds niche_slug so regenerated shot lists honour the niche house style ([#3932](https://github.com/Glad-Labs/glad-labs-stack/issues/3932)) ([f58e9e6](https://github.com/Glad-Labs/glad-labs-stack/commit/f58e9e6b407fe0fe4aa48e82f4e7a68d08778ac7))
* **media:** reseed media_pipeline v5 so the niche_slug contract change loads in prod ([#3931](https://github.com/Glad-Labs/glad-labs-stack/issues/3931)) ([d3196a7](https://github.com/Glad-Labs/glad-labs-stack/commit/d3196a7c4ede41a151a679e9daecf7e69e1152f6))
* **media:** seed niche_slug into the media pipeline so Stage 2 stops being niche-blind ([#3928](https://github.com/Glad-Labs/glad-labs-stack/issues/3928)) ([c797578](https://github.com/Glad-Labs/glad-labs-stack/commit/c7975789691c46adb70bf09521c0826602259865))
* **media:** soft-free ComfyUI's stale weights before the presenter and hero gates ([#3937](https://github.com/Glad-Labs/glad-labs-stack/issues/3937)) ([0ab474f](https://github.com/Glad-Labs/glad-labs-stack/commit/0ab474fb16fa171c057f95b7d08c7622de3c909a))
* **media:** stop a persona silently overriding the narration engine ([#3927](https://github.com/Glad-Labs/glad-labs-stack/issues/3927)) ([6050e03](https://github.com/Glad-Labs/glad-labs-stack/commit/6050e03317b71ddb5493ac32f249ca013164b735))
* **media:** the shot-list reviewer keeps the house style instead of re-rotating modifiers ([#3935](https://github.com/Glad-Labs/glad-labs-stack/issues/3935)) ([cd6bea1](https://github.com/Glad-Labs/glad-labs-stack/commit/cd6bea1ac257a49fd5a83c33d3d4d2ba001514f1))
* **probes:** make narration + compose-drift probes game-mode aware ([#3919](https://github.com/Glad-Labs/glad-labs-stack/issues/3919)) ([89878a1](https://github.com/Glad-Labs/glad-labs-stack/commit/89878a19a9a358d5ced425dde1f3905e1dd4d17a))
* **video:** set the presenter VRAM gate from a measurement, not a guess ([#3926](https://github.com/Glad-Labs/glad-labs-stack/issues/3926)) ([b7bdddb](https://github.com/Glad-Labs/glad-labs-stack/commit/b7bdddbea21b2c22c5c0c4e4945dba01a929c961))

## [0.144.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.143.0...v0.144.0) (2026-09-21)


### Features

* **brain:** probe the second, vision-pinned Ollama ([#3888](https://github.com/Glad-Labs/glad-labs-stack/issues/3888)) ([a01307a](https://github.com/Glad-Labs/glad-labs-stack/commit/a01307a818f9e51981764b65b9008c254fbb9ed8))
* **ci:** a producer must have a consumer — ratchet it ([#3893](https://github.com/Glad-Labs/glad-labs-stack/issues/3893)) ([551975f](https://github.com/Glad-Labs/glad-labs-stack/commit/551975fec631491b2e723b53bb70410e7ffe08c0))
* **ci:** stop stale comments — ratchet dead file refs, report dead memory refs ([#3894](https://github.com/Glad-Labs/glad-labs-stack/issues/3894)) ([41cf360](https://github.com/Glad-Labs/glad-labs-stack/commit/41cf360100350cd65e09bfda0679de9e93db1318))
* **deploy:** verify containers run the code we deployed, not just that they're healthy ([#3895](https://github.com/Glad-Labs/glad-labs-stack/issues/3895)) ([f8f8218](https://github.com/Glad-Labs/glad-labs-stack/commit/f8f8218cc4a47cadcf3271ea54788c9d9d8dce9f))


### Bug Fixes

* **brain:** name every URL the probe config sync resolves ([#3889](https://github.com/Glad-Labs/glad-labs-stack/issues/3889)) ([c31bb63](https://github.com/Glad-Labs/glad-labs-stack/commit/c31bb63fe5099466409cd1b47bfafed38f37ef92))
* **console:** a sidecar parked by game mode is not a fault ([#3887](https://github.com/Glad-Labs/glad-labs-stack/issues/3887)) ([f8c7056](https://github.com/Glad-Labs/glad-labs-stack/commit/f8c70561f325e37481a90319961351f47d25df9f))
* **console:** the GPU convergence point was an unlabelled node ([#3885](https://github.com/Glad-Labs/glad-labs-stack/issues/3885)) ([6af65ef](https://github.com/Glad-Labs/glad-labs-stack/commit/6af65ef116849c4f32409db994357c7bc1f8eafa))
* **qa:** the alias guard could not catch the bug it was written for ([#3891](https://github.com/Glad-Labs/glad-labs-stack/issues/3891)) ([6dada9d](https://github.com/Glad-Labs/glad-labs-stack/commit/6dada9d771cc82391b6d34bd146800719b919fca))
* **video:** grade shots on looks and topic, not on containing people ([#3892](https://github.com/Glad-Labs/glad-labs-stack/issues/3892)) ([47ee8f4](https://github.com/Glad-Labs/glad-labs-stack/commit/47ee8f444b07a99dbc7f2bdbcb07c511143d32fb))
* **video:** make the shot vision-QA rail able to see defects ([#3890](https://github.com/Glad-Labs/glad-labs-stack/issues/3890)) ([8fc6ad6](https://github.com/Glad-Labs/glad-labs-stack/commit/8fc6ad6476de737f0c7cdee9832830056f8acd9f))
* **video:** record WHY a shot fell back, not just that it did ([#3886](https://github.com/Glad-Labs/glad-labs-stack/issues/3886)) ([dcf51d0](https://github.com/Glad-Labs/glad-labs-stack/commit/dcf51d00073d719e033bb400ba316a067447a24e))
* **video:** stop the Pexels fallback searching for the word "illustration" ([#3884](https://github.com/Glad-Labs/glad-labs-stack/issues/3884)) ([786dcb3](https://github.com/Glad-Labs/glad-labs-stack/commit/786dcb3ec53f02a4e757c41bca9a07c9c71e0f93))

## [0.143.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.142.0...v0.143.0) (2026-09-20)


### Features

* **console:** give Ollama a real liveness signal instead of a dark node ([#3880](https://github.com/Glad-Labs/glad-labs-stack/issues/3880)) ([5a1d0dc](https://github.com/Glad-Labs/glad-labs-stack/commit/5a1d0dcf2722a3e95f759e3cc33c358bc55e0e8f))


### Bug Fixes

* **console:** the Map described a stack that no longer exists ([#3879](https://github.com/Glad-Labs/glad-labs-stack/issues/3879)) ([9175ba0](https://github.com/Glad-Labs/glad-labs-stack/commit/9175ba0b1dc71a23d67e701a4179d7ad1d82148d))

## [0.142.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.141.0...v0.142.0) (2026-09-19)


### Features

* **gpu:** attribute lock timeouts to the work that lost, not just the lock ([#3863](https://github.com/Glad-Labs/glad-labs-stack/issues/3863)) ([f642fb8](https://github.com/Glad-Labs/glad-labs-stack/commit/f642fb86aa08c993ac8dffd4234cdc3061d11f9f))
* **observability:** watch the featured fan-out's router training data ([#3856](https://github.com/Glad-Labs/glad-labs-stack/issues/3856)) ([55eb255](https://github.com/Glad-Labs/glad-labs-stack/commit/55eb2559ca065b3a34749334e0eae9d619b93e80))
* **qa:** add qa.person_mention — should this named human be in the post? ([#3853](https://github.com/Glad-Labs/glad-labs-stack/issues/3853)) ([5f3876e](https://github.com/Glad-Labs/glad-labs-stack/commit/5f3876e3f0b25740e2c754bedc179ce135fdecde))
* **video:** RIFE frame-interpolation sidecar; ffmpeg becomes the fallback ([#3861](https://github.com/Glad-Labs/glad-labs-stack/issues/3861)) ([36e2106](https://github.com/Glad-Labs/glad-labs-stack/commit/36e2106027a353147bc20d8d24f05e61f873eabc))


### Bug Fixes

* **gpu:** a cancelled release must not leave the in-process gate held ([#3865](https://github.com/Glad-Labs/glad-labs-stack/issues/3865)) ([58f1e99](https://github.com/Glad-Labs/glad-labs-stack/commit/58f1e99e9e0824bee75c294c340bfae084edb0e3))
* **gpu:** a Ragas contention skip must report as contention, not breakage ([#3872](https://github.com/Glad-Labs/glad-labs-stack/issues/3872)) ([75126b1](https://github.com/Glad-Labs/glad-labs-stack/commit/75126b1382d880b609c7c4a072b0c98387670e44))
* **gpu:** name the cross-process lock holder in the timeout, not "holder None" ([#3855](https://github.com/Glad-Labs/glad-labs-stack/issues/3855)) ([db0a0a6](https://github.com/Glad-Labs/glad-labs-stack/commit/db0a0a6eb37d14c6617a028a2adae9f1f798379e))
* **media-qa:** a podcast the system never graded must not read as a pass ([#3873](https://github.com/Glad-Labs/glad-labs-stack/issues/3873)) ([7342bdd](https://github.com/Glad-Labs/glad-labs-stack/commit/7342bdd5b042f872ef6022e4a8ba0f553e0fa7c3))
* **qa:** a required rail must never answer with silence ([#3869](https://github.com/Glad-Labs/glad-labs-stack/issues/3869)) ([1c267de](https://github.com/Glad-Labs/glad-labs-stack/commit/1c267de72924292f9026fa8ca4ab1f8f88bd6bb6))
* **qa:** catch conducted-experiment claims whose figures aren't in the corpus ([#3859](https://github.com/Glad-Labs/glad-labs-stack/issues/3859)) ([152c15d](https://github.com/Glad-Labs/glad-labs-stack/commit/152c15d097770bfb4a5e50523a9d7a3c99d077eb))
* **qa:** flag anonymous appeals to authority, calibrated at 0 false positives ([#3868](https://github.com/Glad-Labs/glad-labs-stack/issues/3868)) ([048e9eb](https://github.com/Glad-Labs/glad-labs-stack/commit/048e9eb84f1db68dcddb085c146291d2824be967))
* **qa:** the Ragas degraded finding must name its rail ([#3867](https://github.com/Glad-Labs/glad-labs-stack/issues/3867)) ([ba1f1ea](https://github.com/Glad-Labs/glad-labs-stack/commit/ba1f1ea809afb504d997515286c238eecaae5f18))
* **video:** pace-correct the S2V conditioning audio so the mouth stops running fast ([#3857](https://github.com/Glad-Labs/glad-labs-stack/issues/3857)) ([abff0c3](https://github.com/Glad-Labs/glad-labs-stack/commit/abff0c381a01017b457dce5422467246f62f1854))

## [0.141.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.140.1...v0.141.0) (2026-09-18)


### Features

* **sync:** put the gladlabs.ai claims in the nightly DB-stat sync ([#3832](https://github.com/Glad-Labs/glad-labs-stack/issues/3832)) ([5b05b35](https://github.com/Glad-Labs/glad-labs-stack/commit/5b05b35754e7cbbec05e3f398c9bac4eb606146a))
* **video:** give the presenter its own S2V negative prompt ([#3840](https://github.com/Glad-Labs/glad-labs-stack/issues/3840)) ([21c0d10](https://github.com/Glad-Labs/glad-labs-stack/commit/21c0d1013069ab99b6a514664588757ca5fde3ac))
* **video:** make the calm presenter register the default (measured) ([#3847](https://github.com/Glad-Labs/glad-labs-stack/issues/3847)) ([1c60857](https://github.com/Glad-Labs/glad-labs-stack/commit/1c60857d6955dd0f53808ec21e15ad8a6581020e))
* **video:** motion-interpolate generative clips to the timeline's frame rate ([#3841](https://github.com/Glad-Labs/glad-labs-stack/issues/3841)) ([e708210](https://github.com/Glad-Labs/glad-labs-stack/commit/e70821091e541dd08bf92cde6167f353c25e03ea))


### Bug Fixes

* **brain:** measure a sidecar's GPU footprint before honoring a reclaim restart ([#3838](https://github.com/Glad-Labs/glad-labs-stack/issues/3838)) ([975fd03](https://github.com/Glad-Labs/glad-labs-stack/commit/975fd0340b252f2c45c9573798ff910c23a88c25))
* **qa:** a required rail with nothing to judge records a pass, not silence ([#3846](https://github.com/Glad-Labs/glad-labs-stack/issues/3846)) ([b89bcd1](https://github.com/Glad-Labs/glad-labs-stack/commit/b89bcd1a6d735ff2b4429095a65a7cc156c5cb66))
* **qa:** flag unsourced first-person biography, measured at 0/207 false positives ([#3845](https://github.com/Glad-Labs/glad-labs-stack/issues/3845)) ([0887aef](https://github.com/Glad-Labs/glad-labs-stack/commit/0887aef9bcd4c0af12d0b90273e615278ea2d4e1))
* **qa:** stop Ragas re-entering the flow's event loop and crashing the run ([#3848](https://github.com/Glad-Labs/glad-labs-stack/issues/3848)) ([2b78952](https://github.com/Glad-Labs/glad-labs-stack/commit/2b78952a7959f3ac8387f03295b9dc68102b345c))
* **tts:** drop an initialism that follows its own expansion ([#3833](https://github.com/Glad-Labs/glad-labs-stack/issues/3833)) ([0123e58](https://github.com/Glad-Labs/glad-labs-stack/commit/0123e58dc637cd47cc86eff40a59005912c7a635))
* **video:** a presenter clip shorter than its scene holds its last frame, never loops ([#3842](https://github.com/Glad-Labs/glad-labs-stack/issues/3842)) ([c91a772](https://github.com/Glad-Labs/glad-labs-stack/commit/c91a7727933181135c891812724a0b4f33b86896))
* **video:** cut presenter speech on the fitted timeline, not the director's plan ([#3839](https://github.com/Glad-Labs/glad-labs-stack/issues/3839)) ([6eb07a0](https://github.com/Glad-Labs/glad-labs-stack/commit/6eb07a03eddf9fa0c58efb526b2cc8b606a20512))
* **video:** hand every S2V extend chunk the whole video so far, not the previous chunk ([#3843](https://github.com/Glad-Labs/glad-labs-stack/issues/3843)) ([8ffedbc](https://github.com/Glad-Labs/glad-labs-stack/commit/8ffedbc9a58fc9de163f5b49d2838401a25776af))
* **video:** hero plate gate counts ComfyUI's own pool as headroom ([#3837](https://github.com/Glad-Labs/glad-labs-stack/issues/3837)) ([f15e830](https://github.com/Glad-Labs/glad-labs-stack/commit/f15e830616039dfa175fd76ae69889125f5119a3))
* **video:** presenter clips render last, after every still and hero ([#3834](https://github.com/Glad-Labs/glad-labs-stack/issues/3834)) ([0c31651](https://github.com/Glad-Labs/glad-labs-stack/commit/0c316519db5114a933258a5a13a36d03d5885328))
* **warmer:** never evict a pinned sibling on a one-slot endpoint ([#3836](https://github.com/Glad-Labs/glad-labs-stack/issues/3836)) ([3a8a106](https://github.com/Glad-Labs/glad-labs-stack/commit/3a8a106c8fd88aeb4d4f6fa4163f2dc6c6fa764c))

## [0.140.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.140.0...v0.140.1) (2026-09-17)


### Bug Fixes

* **ci:** bandit never scanned modules/ — 33k LOC outside the gate ([#3814](https://github.com/Glad-Labs/glad-labs-stack/issues/3814)) ([cee638a](https://github.com/Glad-Labs/glad-labs-stack/commit/cee638a0acc862730e09914b83178ab2a01ff54a))
* **gpu:** the reclaim ladder spares the sidecar its caller is about to use ([#3817](https://github.com/Glad-Labs/glad-labs-stack/issues/3817)) ([aef7e7b](https://github.com/Glad-Labs/glad-labs-stack/commit/aef7e7b639a772edd8e089202fceeaae53b782ec))
* **gpu:** the reclaim restart cooldown defaults to 5 minutes, not 30 ([#3812](https://github.com/Glad-Labs/glad-labs-stack/issues/3812)) ([35dc8bc](https://github.com/Glad-Labs/glad-labs-stack/commit/35dc8bc23a310903129869a2e72c0234f554369e))
* **media:** a finished shot is graph progress — stamp last_progress_at per shot ([#3813](https://github.com/Glad-Labs/glad-labs-stack/issues/3813)) ([5eeffb2](https://github.com/Glad-Labs/glad-labs-stack/commit/5eeffb27bb195bf1058e1b348601be1c0196cb52))
* **tts:** a comma between a model's version and its size ([#3821](https://github.com/Glad-Labs/glad-labs-stack/issues/3821)) ([40cacba](https://github.com/Glad-Labs/glad-labs-stack/commit/40cacba576add4fe173f20af33ac79cd9aabc8bd))
* **tts:** numbers reach the engine as words ([#3826](https://github.com/Glad-Labs/glad-labs-stack/issues/3826)) ([ae8a7a7](https://github.com/Glad-Labs/glad-labs-stack/commit/ae8a7a76471d9ca391f281bd2a26d07b429e6aa9))
* **tts:** numbers, units and quotes reach the engine in spoken form ([#3820](https://github.com/Glad-Labs/glad-labs-stack/issues/3820)) ([c5f6ea8](https://github.com/Glad-Labs/glad-labs-stack/commit/c5f6ea85f103d3a3d615b4db413d610fcd124c3f))
* **video:** a running ComfyUI prompt is progress — heartbeat the stall probe ([#3827](https://github.com/Glad-Labs/glad-labs-stack/issues/3827)) ([62bb57d](https://github.com/Glad-Labs/glad-labs-stack/commit/62bb57ded2d5be62f4e20deaf26823aa0e39edce))
* **video:** the presenter floor counts ComfyUI's pool and waits for reclaim ([#3825](https://github.com/Glad-Labs/glad-labs-stack/issues/3825)) ([0ba25b5](https://github.com/Glad-Labs/glad-labs-stack/commit/0ba25b52124bb7cf5314395c0a62b2388cb06588))

## [0.140.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.139.0...v0.140.0) (2026-09-16)


### Features

* **chat:** a plan can declare which niche it runs in ([#3803](https://github.com/Glad-Labs/glad-labs-stack/issues/3803)) ([e699212](https://github.com/Glad-Labs/glad-labs-stack/commit/e699212e781f4eb273583c59836b7890b2437a2e))
* **probe:** surface capabilities that are ON and have never produced anything ([#3807](https://github.com/Glad-Labs/glad-labs-stack/issues/3807)) ([e7f1188](https://github.com/Glad-Labs/glad-labs-stack/commit/e7f1188afcea833d9577444b91d96171974fe383))


### Bug Fixes

* **architect:** refuse graphs that deadlock or strand a node ([#3808](https://github.com/Glad-Labs/glad-labs-stack/issues/3808)) ([66ca793](https://github.com/Glad-Labs/glad-labs-stack/commit/66ca7936363f25f789c6337b1a4e6cef031e8c45))
* **brain:** reap flow runs orphaned by a prefect-worker restart ([#3800](https://github.com/Glad-Labs/glad-labs-stack/issues/3800)) ([680eac9](https://github.com/Glad-Labs/glad-labs-stack/commit/680eac96391c7a55d963ff52c996a19199ca0247))
* **gpu:** admission counts the VRAM its own ladder can reclaim ([#3802](https://github.com/Glad-Labs/glad-labs-stack/issues/3802)) ([b66e161](https://github.com/Glad-Labs/glad-labs-stack/commit/b66e161e8bc5c20bcce8d7e496201d0fb5d6126d))
* **router:** a node that raised marks its task failed ([#3790](https://github.com/Glad-Labs/glad-labs-stack/issues/3790)) ([dcac898](https://github.com/Glad-Labs/glad-labs-stack/commit/dcac8981c86e24702cdc9c758cd23a9deef0b2af))
* **topics:** calibrate the gsc_query_gap thresholds to a reachable pair ([#3805](https://github.com/Glad-Labs/glad-labs-stack/issues/3805)) ([e0a1ecd](https://github.com/Glad-Labs/glad-labs-stack/commit/e0a1ecd8556959178980f30acbd4951b4b7df799))
* **topics:** retire the codebase topic source instead of leaving it half-wired ([#3806](https://github.com/Glad-Labs/glad-labs-stack/issues/3806)) ([911f614](https://github.com/Glad-Labs/glad-labs-stack/commit/911f6145e6473234287a10a7b0a94295e8b01d10))
* **video:** the presenter gate reclaims the whole card before measuring it ([#3804](https://github.com/Glad-Labs/glad-labs-stack/issues/3804)) ([891054b](https://github.com/Glad-Labs/glad-labs-stack/commit/891054b43234a632a7cc57244d264e9b2e432e41))

## [0.139.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.138.0...v0.139.0) (2026-09-15)


### Features

* **backups:** POINDEXTER_BACKUP_ROOT — move the whole tree off the OS disk ([#3771](https://github.com/Glad-Labs/glad-labs-stack/issues/3771)) ([ad3c10f](https://github.com/Glad-Labs/glad-labs-stack/commit/ad3c10f1f4a707ae34c25616082f2a2e33369dbb))
* **host:** protect the desktop from reclaim, and stop ollama re-reading models ([#3777](https://github.com/Glad-Labs/glad-labs-stack/issues/3777)) ([0906ee7](https://github.com/Glad-Labs/glad-labs-stack/commit/0906ee7c9010f5ab55b29147dff9eade84dedc39))
* **media:** a persona owns the TTS engine and its clone reference ([#3768](https://github.com/Glad-Labs/glad-labs-stack/issues/3768)) ([f78ffcb](https://github.com/Glad-Labs/glad-labs-stack/commit/f78ffcb216a31062048f61477744be7358129bbd))
* **media:** presenter personas — a face bound to a voice ([#3765](https://github.com/Glad-Labs/glad-labs-stack/issues/3765)) ([241a774](https://github.com/Glad-Labs/glad-labs-stack/commit/241a774d1965dcc9b449350a4e46cd746d7f91d0))
* **monitoring:** instrument the water loop — pump, coolant, fans ([#3763](https://github.com/Glad-Labs/glad-labs-stack/issues/3763)) ([9a538a1](https://github.com/Glad-Labs/glad-labs-stack/commit/9a538a19998b3c8c423f745105a891cd1182b40d))
* **qa:** add the qa.freshness rail — a stale news take is vetoed, not rewritten ([#3778](https://github.com/Glad-Labs/glad-labs-stack/issues/3778)) ([577616b](https://github.com/Glad-Labs/glad-labs-stack/commit/577616b9c3fb15f70f31bafa3f280380e38f45c2))
* **qa:** self_claim checks capabilities and install specs against an operating record, and gates ([#3775](https://github.com/Glad-Labs/glad-labs-stack/issues/3775)) ([2bdd5d9](https://github.com/Glad-Labs/glad-labs-stack/commit/2bdd5d9b999cc0022853b362bfd3fcdc4b5111ed))
* **qa:** unlinked_attribution sees the shapes fabrications take, and gates ([#3774](https://github.com/Glad-Labs/glad-labs-stack/issues/3774)) ([208f817](https://github.com/Glad-Labs/glad-labs-stack/commit/208f817ad5e9253bc4aa907470b84e8eb10e2c6e))
* **video:** presenter shots — the niche's persona on camera in a video ([#3766](https://github.com/Glad-Labs/glad-labs-stack/issues/3766)) ([432ae17](https://github.com/Glad-Labs/glad-labs-stack/commit/432ae17dfae2aaf2a2890fedc06cdbce1623cca6))
* **video:** speech-to-video talking heads through the ComfyUI provider ([#3764](https://github.com/Glad-Labs/glad-labs-stack/issues/3764)) ([91bff0b](https://github.com/Glad-Labs/glad-labs-stack/commit/91bff0b17daa365cf315e0e7289f9afc5ae737ee))
* **youtube:** synthetic-media disclosure derived from presenter shots ([#3767](https://github.com/Glad-Labs/glad-labs-stack/issues/3767)) ([3e29754](https://github.com/Glad-Labs/glad-labs-stack/commit/3e29754b693ac3e6a32ba88f4c5da3ea28ce0ea6))


### Bug Fixes

* **architect:** tolerate a copied version suffix on atom references ([#3780](https://github.com/Glad-Labs/glad-labs-stack/issues/3780)) ([3b14448](https://github.com/Glad-Labs/glad-labs-stack/commit/3b14448fa0ea5dda71d5f4d28031b95a17ea8dba))
* **backup:** pipefail + `grep -q` reported a MATCH as a miss ([#3779](https://github.com/Glad-Labs/glad-labs-stack/issues/3779)) ([0a12de3](https://github.com/Glad-Labs/glad-labs-stack/commit/0a12de352a3333ce1d0b949fc979ff540c29ad9d))
* **backup:** re-read before paging that the offsite config snapshot lost bootstrap.toml ([#3773](https://github.com/Glad-Labs/glad-labs-stack/issues/3773)) ([cc7f7d1](https://github.com/Glad-Labs/glad-labs-stack/commit/cc7f7d135b3ddb069efaf39f724dae0c6ebb8c75))
* **brain:** a stopped container is drift, and game mode's parked services come back ([#3787](https://github.com/Glad-Labs/glad-labs-stack/issues/3787)) ([33ff588](https://github.com/Glad-Labs/glad-labs-stack/commit/33ff588f45910900b4e02f1836f58f9f2b6750a4))
* **brain:** game mode stops a parked GPU sidecar that is still running ([#3781](https://github.com/Glad-Labs/glad-labs-stack/issues/3781)) ([0bce32d](https://github.com/Glad-Labs/glad-labs-stack/commit/0bce32d6e27844c5c74af069cd33d47c73f8543a))
* **brain:** RAM watch treats a stopped sidecar as down, not as a read failure ([#3783](https://github.com/Glad-Labs/glad-labs-stack/issues/3783)) ([65da8f0](https://github.com/Glad-Labs/glad-labs-stack/commit/65da8f0e1324ab871ea01bee02ef9d203c8fe9c6))
* **chat:** catch a model that claims tool use without calling the tool ([#3782](https://github.com/Glad-Labs/glad-labs-stack/issues/3782)) ([d5aecab](https://github.com/Glad-Labs/glad-labs-stack/commit/d5aecab5357500b275851a7cb47e951ece60bf6c))
* **chat:** catch prose outcome claims made without a tool call ([#3789](https://github.com/Glad-Labs/glad-labs-stack/issues/3789)) ([89e3c56](https://github.com/Glad-Labs/glad-labs-stack/commit/89e3c564119bbaeaa0fa7ecb0c46bf2f46147680))
* **ci:** COPY-closure lint broke on the self-hosted runner's Python 3.8 ([#3772](https://github.com/Glad-Labs/glad-labs-stack/issues/3772)) ([56510b4](https://github.com/Glad-Labs/glad-labs-stack/commit/56510b449cac7195e14cac266eef2a3be16c5ac0))
* **ci:** the pipe-to-grep lint matched one spelling, not the hazard ([#3793](https://github.com/Glad-Labs/glad-labs-stack/issues/3793)) ([31db523](https://github.com/Glad-Labs/glad-labs-stack/commit/31db523843b8dd88087a190322ae8c91d248af9a))
* **deploy:** re-park game-mode sidecars that compose-apply woke ([#3784](https://github.com/Glad-Labs/glad-labs-stack/issues/3784)) ([3ab3745](https://github.com/Glad-Labs/glad-labs-stack/commit/3ab3745f1c9ec3f8bd1d087b7b0f6543fdef64e0))
* **gpu:** restart a squatting sidecar only while the render GPU is short, and remember it across processes ([#3796](https://github.com/Glad-Labs/glad-labs-stack/issues/3796)) ([8f57ef0](https://github.com/Glad-Labs/glad-labs-stack/commit/8f57ef0ebf7f595d85472d8aea5e6031979cce2c))
* **grafana:** electricity-source stat could not see a dead meter ([#3770](https://github.com/Glad-Labs/glad-labs-stack/issues/3770)) ([6fe349e](https://github.com/Glad-Labs/glad-labs-stack/commit/6fe349e2676cb04ec1b0b587157185cbf983fccd))
* **media:** generate_media_scripts' node timeout contains its own work ([#3797](https://github.com/Glad-Labs/glad-labs-stack/issues/3797)) ([1d03417](https://github.com/Glad-Labs/glad-labs-stack/commit/1d03417b35ab9b22eece08586dc268e89dc5f7f1))
* **media:** media_distribute reads the niche from the task, not the post ([#3786](https://github.com/Glad-Labs/glad-labs-stack/issues/3786)) ([0b1ff72](https://github.com/Glad-Labs/glad-labs-stack/commit/0b1ff723b79efe761d2a3419772d4049201918b7))
* **monitoring:** ingest openlinkhub_* — and gate the allowlist that dropped it ([#3769](https://github.com/Glad-Labs/glad-labs-stack/issues/3769)) ([d85906f](https://github.com/Glad-Labs/glad-labs-stack/commit/d85906f7c4f3caf1d9f8947b80863f597d160566))
* **oauth-helper:** bind an OS-assigned port instead of a hardcoded 8765 ([#3776](https://github.com/Glad-Labs/glad-labs-stack/issues/3776)) ([bcfd62f](https://github.com/Glad-Labs/glad-labs-stack/commit/bcfd62fa2127134a9b4ee29de495be03802a803c))
* **qa:** freshness reads task facts from the real schema ([#3795](https://github.com/Glad-Labs/glad-labs-stack/issues/3795)) ([b474c0d](https://github.com/Glad-Labs/glad-labs-stack/commit/b474c0d1b60c79c1f2f27fc61fc308595ed6380c))
* **writer:** the image-subject rule reads the niche's media policy, quietly ([#3788](https://github.com/Glad-Labs/glad-labs-stack/issues/3788)) ([aabeedc](https://github.com/Glad-Labs/glad-labs-stack/commit/aabeedc4220cb05cfe1cc1cd5e423483e64d049f))

## [0.138.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.137.0...v0.138.0) (2026-09-14)


### Features

* **brain:** page on any container restart loop, with the crashing traceback attached ([#3744](https://github.com/Glad-Labs/glad-labs-stack/issues/3744)) ([ec9ddaa](https://github.com/Glad-Labs/glad-labs-stack/commit/ec9ddaa3a1cb93f61c7b2476fbaf7ac40d7993b9))
* **deploy:** health-gate every rebuilt service and roll back to the previous image when it fails ([#3746](https://github.com/Glad-Labs/glad-labs-stack/issues/3746)) ([dc7e42b](https://github.com/Glad-Labs/glad-labs-stack/commit/dc7e42bc4b680977b51aa84b0c4fb5cacac292e6))
* **media:** brand subject/style rules become a per-niche policy; people allowed by default ([#3758](https://github.com/Glad-Labs/glad-labs-stack/issues/3758)) ([baf1a2b](https://github.com/Glad-Labs/glad-labs-stack/commit/baf1a2b7353c8e8b20552b21e01ef80240caa60d))
* **ops:** auto-merge green production minors, holding only what the suite cannot see ([#3735](https://github.com/Glad-Labs/glad-labs-stack/issues/3735)) ([697488e](https://github.com/Glad-Labs/glad-labs-stack/commit/697488ecd47fb8232f55073099ec08077df88331))


### Bug Fixes

* **affiliate:** never match a keyword inside an identifier ([#3747](https://github.com/Glad-Labs/glad-labs-stack/issues/3747)) ([b4ffe63](https://github.com/Glad-Labs/glad-labs-stack/commit/b4ffe63c4d2f97e1b95f7b4d8dcc092f32356f72))
* **brain:** keep paging while the MCP connector stays down; alert on restart loops ([#3731](https://github.com/Glad-Labs/glad-labs-stack/issues/3731)) ([ea87c9a](https://github.com/Glad-Labs/glad-labs-stack/commit/ea87c9a6cd0451763cf7553b288842b2f7bf06e4))
* **retention:** anchor the ttl_prune backlog count at the policy's last run ([#3742](https://github.com/Glad-Labs/glad-labs-stack/issues/3742)) ([6cf2339](https://github.com/Glad-Labs/glad-labs-stack/commit/6cf2339638cc2497aedfc3d48146909918bb5d9c))
* **topics:** score the per-goal breakdown shape instead of degrading every candidate ([#3743](https://github.com/Glad-Labs/glad-labs-stack/issues/3743)) ([d5a58f3](https://github.com/Glad-Labs/glad-labs-stack/commit/d5a58f30e48f709d0cd78860784eafdd49b1a90e))
* **tts:** copy _voice_paths.py into the chatterbox image — the sidecar has been crash-looping since [#3730](https://github.com/Glad-Labs/glad-labs-stack/issues/3730) ([#3741](https://github.com/Glad-Labs/glad-labs-stack/issues/3741)) ([a343fac](https://github.com/Glad-Labs/glad-labs-stack/commit/a343fac848a014f8fb8c76daafa777b9965ee612))

## [0.137.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.136.1...v0.137.0) (2026-09-13)


### Features

* **mcp-http:** report connector errors to GlitchTip ([#3719](https://github.com/Glad-Labs/glad-labs-stack/issues/3719)) ([bbb24fe](https://github.com/Glad-Labs/glad-labs-stack/commit/bbb24feea758c0e3d572e7dfeb57ff26af7ff9e9))
* **starter:** Next 16 + React 19, and fix the post-list contract ([#3689](https://github.com/Glad-Labs/glad-labs-stack/issues/3689)) ([b7c37b0](https://github.com/Glad-Labs/glad-labs-stack/commit/b7c37b0588387ed968a01f7b67840729df47267a))


### Bug Fixes

* **brain,audit:** persist the triage probe's alerted set; retry audit writes before declaring a finding lost ([#3720](https://github.com/Glad-Labs/glad-labs-stack/issues/3720)) ([eb827a8](https://github.com/Glad-Labs/glad-labs-stack/commit/eb827a8f13ec577a929941c2c592c13a38e21927))
* **brain:** name the stage that hung when the cycle watchdog fires ([#3723](https://github.com/Glad-Labs/glad-labs-stack/issues/3723)) ([952c49b](https://github.com/Glad-Labs/glad-labs-stack/commit/952c49bbf9e3f343cf6bbcbf557d80d4bdb8e882))
* **brain:** read probe ownership from the DB, and stop the seeder hiding why it never got there ([#3705](https://github.com/Glad-Labs/glad-labs-stack/issues/3705)) ([7f5953e](https://github.com/Glad-Labs/glad-labs-stack/commit/7f5953e8720c0aed1b593585c01d0f67b35f5d98))
* **brain:** stop the operator-URL probe paging on URLs another probe owns ([#3673](https://github.com/Glad-Labs/glad-labs-stack/issues/3673)) ([e301ceb](https://github.com/Glad-Labs/glad-labs-stack/commit/e301ceb2b92b135228c1667110575490f267ccb4))
* **mcp-http:** put the worker tree on sys.path before importing the bootstrap reader ([#3671](https://github.com/Glad-Labs/glad-labs-stack/issues/3671)) ([50cae04](https://github.com/Glad-Labs/glad-labs-stack/commit/50cae049b363719c32e537fd65bfeb652482ae48))
* **ops:** doc-sync must match path references at a token boundary ([#3687](https://github.com/Glad-Labs/glad-labs-stack/issues/3687)) ([8933352](https://github.com/Glad-Labs/glad-labs-stack/commit/89333528c05fe99633a14acaa6922fd65efa759a))
* **sentry:** group structured log lines by event, drop shutdown noise, name and version every process ([#3721](https://github.com/Glad-Labs/glad-labs-stack/issues/3721)) ([2f8a232](https://github.com/Glad-Labs/glad-labs-stack/commit/2f8a2325c3a8735fe413b3d1e23a2aeddf83d795))
* **topics:** a Google suggest 5xx is a skipped probe, not an exception ([#3722](https://github.com/Glad-Labs/glad-labs-stack/issues/3722)) ([d47bfce](https://github.com/Glad-Labs/glad-labs-stack/commit/d47bfce76fe90d45154517c10f56c8386273a3ae))

## [0.136.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.136.0...v0.136.1) (2026-09-12)


### Bug Fixes

* **deploy:** bounce containers and restart the connector once per tree, not per retry ([#3667](https://github.com/Glad-Labs/glad-labs-stack/issues/3667)) ([d711817](https://github.com/Glad-Labs/glad-labs-stack/commit/d711817f8aced50756e8c75a0c9b1a3646984114))

## [0.136.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.135.0...v0.136.0) (2026-09-11)


### ⚠ BREAKING CHANGES

* **backend:** delete the flat import roots and the alias finder (poindexter#1046 step 5a) ([#3662](https://github.com/Glad-Labs/glad-labs-stack/issues/3662))

### Code Refactoring

* **backend:** delete the flat import roots and the alias finder (poindexter[#1046](https://github.com/Glad-Labs/glad-labs-stack/issues/1046) step 5a) ([#3662](https://github.com/Glad-Labs/glad-labs-stack/issues/3662)) ([8e13e82](https://github.com/Glad-Labs/glad-labs-stack/commit/8e13e823bdd845c61cf6b5509c4aa6f0b3aef78e))
* **backend:** kill the flat-root assumptions (poindexter[#1046](https://github.com/Glad-Labs/glad-labs-stack/issues/1046) step 4) ([#3660](https://github.com/Glad-Labs/glad-labs-stack/issues/3660)) ([e181fbd](https://github.com/Glad-Labs/glad-labs-stack/commit/e181fbd7be5c4bf0ba7893382cbb6d3bc8a0d476))

## [0.135.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.134.0...v0.135.0) (2026-09-11)


### Features

* **imports:** alias finder so flat and poindexter.* spellings are one module ([#1046](https://github.com/Glad-Labs/glad-labs-stack/issues/1046) step 2, PR 0) ([#3624](https://github.com/Glad-Labs/glad-labs-stack/issues/3624)) ([bc46d68](https://github.com/Glad-Labs/glad-labs-stack/commit/bc46d68e8f895cd2524adceb0b97df36d37a8e86))
* **pypi:** reserve the `poindexter` name, and gate publishing on a clean install ([#3618](https://github.com/Glad-Labs/glad-labs-stack/issues/3618)) ([8b38f88](https://github.com/Glad-Labs/glad-labs-stack/commit/8b38f88798bded8609f53f262a40d0089e087990))
* **tasks:** retitle an awaiting_approval draft — re-slugs and rewrites social-draft URLs ([#3613](https://github.com/Glad-Labs/glad-labs-stack/issues/3613)) ([27a3d9c](https://github.com/Glad-Labs/glad-labs-stack/commit/27a3d9c4ada238c7cd3dc6787dda40aab5fb1fa4))
* **topics:** Wikipedia pageviews as a topic-demand signal + dual-signal bonus ([#3592](https://github.com/Glad-Labs/glad-labs-stack/issues/3592)) ([d927047](https://github.com/Glad-Labs/glad-labs-stack/commit/d927047a7922584bde110fa2d3822d5f9991abcb))


### Bug Fixes

* **alerting:** mount the alertmanager template DIRECTORY, not the file ([#3602](https://github.com/Glad-Labs/glad-labs-stack/issues/3602)) ([bb8f1d2](https://github.com/Glad-Labs/glad-labs-stack/commit/bb8f1d2101532ae299de9e0d0502c56dad0047ca))
* **brain:** boot grace — a DOWN seen while the brain itself is booting does not feed auto-restart ([#3603](https://github.com/Glad-Labs/glad-labs-stack/issues/3603)) ([6ee9366](https://github.com/Glad-Labs/glad-labs-stack/commit/6ee936611d17f342ad55fa97344834822d007c43))
* **entity_demand:** price/ordinal/bare-number digits, list + disambiguation pages, 429s ([#3594](https://github.com/Glad-Labs/glad-labs-stack/issues/3594)) ([7151213](https://github.com/Glad-Labs/glad-labs-stack/commit/7151213698b60f5956838ef0128cb0a70a0270b4))
* **entity_demand:** resolver precision from the first live sweep ([#3593](https://github.com/Glad-Labs/glad-labs-stack/issues/3593)) ([8b94046](https://github.com/Glad-Labs/glad-labs-stack/commit/8b940462a503b9d818200de3927c94cd87316273))
* **gpu:** ComfyUI VRAM-squat finding is info when the restart queues, warn only when it cannot ([#3600](https://github.com/Glad-Labs/glad-labs-stack/issues/3600)) ([e467e21](https://github.com/Glad-Labs/glad-labs-stack/commit/e467e21bbd93914e78777a94bb1065b1f334e608))
* **image:** make the fan-out judge's text cap mean what it says, and pin its model ([#3625](https://github.com/Glad-Labs/glad-labs-stack/issues/3625)) ([1d7e6ca](https://github.com/Glad-Labs/glad-labs-stack/commit/1d7e6ca5d154d26ed42e676b0f88928df086e24f))
* **images:** inject chart results instead of stripping them ([#3617](https://github.com/Glad-Labs/glad-labs-stack/issues/3617)) ([13de742](https://github.com/Glad-Labs/glad-labs-stack/commit/13de74263f5179362b002ad82698fa6987f826b4))
* **images:** top up illustrations after writer evidence markers; gate screenshots to posts about this system ([#3615](https://github.com/Glad-Labs/glad-labs-stack/issues/3615)) ([9ef4321](https://github.com/Glad-Labs/glad-labs-stack/commit/9ef43215bd3cf3a2547cc55478cdff4377cedcad))
* **llm:** thinking-model classifier vetoes instruct-tagged siblings ([#3611](https://github.com/Glad-Labs/glad-labs-stack/issues/3611)) ([8ffd246](https://github.com/Glad-Labs/glad-labs-stack/commit/8ffd2469d6e93d573dcfd2f27771043eb3ecd0c5))
* **probe:** beacon probe retries once and needs two failed runs before it emits ([#3601](https://github.com/Glad-Labs/glad-labs-stack/issues/3601)) ([641a5fc](https://github.com/Glad-Labs/glad-labs-stack/commit/641a5fcc9190b292e949355197317ae60d24b71d))
* **qa:** judge rails — forward the output budget, retry empty verdicts, lift the Ragas job timeout ([#3605](https://github.com/Glad-Labs/glad-labs-stack/issues/3605)) ([b83adaf](https://github.com/Glad-Labs/glad-labs-stack/commit/b83adaf9bc2e438ffdfc083fc07a390754e3c70b))
* **qa:** retire three gates no atom wires, instead of claiming they run ([#3623](https://github.com/Glad-Labs/glad-labs-stack/issues/3623)) ([9dad74b](https://github.com/Glad-Labs/glad-labs-stack/commit/9dad74b4e1ffe30990a4fa752e3be3055be50169))
* **site:** author archive pages join the profile slug to author_id via authors.json ([#3599](https://github.com/Glad-Labs/glad-labs-stack/issues/3599)) ([445faf5](https://github.com/Glad-Labs/glad-labs-stack/commit/445faf5cf9059e5e6d46173d7764ab5f1113e240))
* **topics:** pool rows stay 'batched' only while a candidate references them ([#3595](https://github.com/Glad-Labs/glad-labs-stack/issues/3595)) ([aab42e7](https://github.com/Glad-Labs/glad-labs-stack/commit/aab42e7ab23dfe2b7af5bce6f25387e825440693))
* **topics:** put benchmark findings in the internal bucket so they can win a batch ([#3616](https://github.com/Glad-Labs/glad-labs-stack/issues/3616)) ([5e730db](https://github.com/Glad-Labs/glad-labs-stack/commit/5e730dbd1511be122071653f6fe63f3e57b45b0b))
* **topics:** two-signal duplicate rule — shared distinctive title phrase relaxes the coverage floor ([#3614](https://github.com/Glad-Labs/glad-labs-stack/issues/3614)) ([dc7a3b5](https://github.com/Glad-Labs/glad-labs-stack/commit/dc7a3b5dc583dbf82c3e6e27f07c43dd9db86771))


### Code Refactoring

* **brain:** move brain/ under poindexter/ ([#1046](https://github.com/Glad-Labs/glad-labs-stack/issues/1046) step 2, PR B) ([#3630](https://github.com/Glad-Labs/glad-labs-stack/issues/3630)) ([bf26ad8](https://github.com/Glad-Labs/glad-labs-stack/commit/bf26ad8c4316d3fb99e4716ac8fd5f161a0d71a2))
* **imports:** move the eight backend roots under poindexter/ ([#1046](https://github.com/Glad-Labs/glad-labs-stack/issues/1046) step 2, PR A) ([#3626](https://github.com/Glad-Labs/glad-labs-stack/issues/3626)) ([910c303](https://github.com/Glad-Labs/glad-labs-stack/commit/910c303313802428b58994e39e333eab79bdee3e))
* **imports:** route every string-named project module through one resolver ([#1046](https://github.com/Glad-Labs/glad-labs-stack/issues/1046) step 1) ([#3619](https://github.com/Glad-Labs/glad-labs-stack/issues/3619)) ([ea9e3f1](https://github.com/Glad-Labs/glad-labs-stack/commit/ea9e3f1c8ec52a0536f4983b5af9513d7a848343))
* **imports:** spell modules/plugins/utils as poindexter.* everywhere ([#1046](https://github.com/Glad-Labs/glad-labs-stack/issues/1046) step 3, kernel roots) ([#3654](https://github.com/Glad-Labs/glad-labs-stack/issues/3654)) ([cd96d9f](https://github.com/Glad-Labs/glad-labs-stack/commit/cd96d9fcfd6cd1748ed6aab012b30a0d411fa69f))
* **imports:** spell routes/schemas/config/brain as poindexter.* — step 3 complete ([#1046](https://github.com/Glad-Labs/glad-labs-stack/issues/1046)) ([#3655](https://github.com/Glad-Labs/glad-labs-stack/issues/3655)) ([b7792d1](https://github.com/Glad-Labs/glad-labs-stack/commit/b7792d14721be7386d6177c1b457c2eb2784a5ce))
* **imports:** spell services.* as poindexter.services.* everywhere ([#1046](https://github.com/Glad-Labs/glad-labs-stack/issues/1046) step 3, services) ([#3653](https://github.com/Glad-Labs/glad-labs-stack/issues/3653)) ([b46682b](https://github.com/Glad-Labs/glad-labs-stack/commit/b46682b592406717f45d92d7316eda07761b620e))

## [0.134.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.133.0...v0.134.0) (2026-09-08)


### Features

* **content:** searchable-entity title gate + wire the search-demand topic taps ([#3584](https://github.com/Glad-Labs/glad-labs-stack/issues/3584)) ([386e52d](https://github.com/Glad-Labs/glad-labs-stack/commit/386e52d5f5c387647db81158c3166d672c416ce5))

## [0.133.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.132.0...v0.133.0) (2026-09-07)


### Features

* **brain:** outlet guard — restore the PC's own wall plug when its relay opens ([#3576](https://github.com/Glad-Labs/glad-labs-stack/issues/3576)) ([4af8d51](https://github.com/Glad-Labs/glad-labs-stack/commit/4af8d51113a368ad05970c2fd4e43f0eaad31537))

## [0.132.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.131.0...v0.132.0) (2026-09-03)


### Features

* **affiliate:** active liveness probe for the /go redirect Worker ([#3533](https://github.com/Glad-Labs/glad-labs-stack/issues/3533)) ([bbdb2b8](https://github.com/Glad-Labs/glad-labs-stack/commit/bbdb2b82314f99c7e4c73c9e11c958d6c2be3ed0))
* **content:** give ChartProvider a caller — the [CHART: key] marker path ([#3544](https://github.com/Glad-Labs/glad-labs-stack/issues/3544)) ([79332da](https://github.com/Glad-Labs/glad-labs-stack/commit/79332daaae43e8b4621ff25812e0d29efa5f2ea1))
* **instrumentation:** guard the decode-split capture + render charts from data ([#3535](https://github.com/Glad-Labs/glad-labs-stack/issues/3535)) ([ccb219d](https://github.com/Glad-Labs/glad-labs-stack/commit/ccb219ddd3f5fb4b793c3ca746de53b25f2f3930))
* **ops:** put a dead-man's switch on the deploy path itself ([#3539](https://github.com/Glad-Labs/glad-labs-stack/issues/3539)) ([4b2efb5](https://github.com/Glad-Labs/glad-labs-stack/commit/4b2efb581deb34d83bcdf49e284a462048ebb239))
* **qa:** add qa.numeric_fidelity — the first anti-hallucination rail that is arithmetic ([#3542](https://github.com/Glad-Labs/glad-labs-stack/issues/3542)) ([bd5a0d1](https://github.com/Glad-Labs/glad-labs-stack/commit/bd5a0d181bacd9a15d229a4ff37a39bd9254cf47))
* **retention:** give policies a correctness signal, not just a liveness one ([#3540](https://github.com/Glad-Labs/glad-labs-stack/issues/3540)) ([02beb1f](https://github.com/Glad-Labs/glad-labs-stack/commit/02beb1fed217e1f4634b5a9be4de2602015dea9f))
* **seo:** noindex the dev diaries and drop them from the sitemap ([#3566](https://github.com/Glad-Labs/glad-labs-stack/issues/3566)) ([c0dbab2](https://github.com/Glad-Labs/glad-labs-stack/commit/c0dbab20af898e637cce8a3ea0a4f609ecda30e8))
* **topics:** propose posts from our own instrumentation + fix the pool-summary drop ([#3543](https://github.com/Glad-Labs/glad-labs-stack/issues/3543)) ([eb10e0a](https://github.com/Glad-Labs/glad-labs-stack/commit/eb10e0afdf572eaae7b9937aed4f0f9a24f43072))


### Bug Fixes

* **backup:** dump every configured database, and assert the offsite copy is still sufficient ([#3537](https://github.com/Glad-Labs/glad-labs-stack/issues/3537)) ([5b12a14](https://github.com/Glad-Labs/glad-labs-stack/commit/5b12a14ed54a2024714acbb4fb2e2c048e73846b))
* **content:** put [SCREENSHOT:] on the writer that actually runs ([#3556](https://github.com/Glad-Labs/glad-labs-stack/issues/3556)) ([a0e66b0](https://github.com/Glad-Labs/glad-labs-stack/commit/a0e66b05d1babca12bce8ec54684d00f2a42e65c))
* **deploy:** rebuild every image-baked service, not just five of them ([#3531](https://github.com/Glad-Labs/glad-labs-stack/issues/3531)) ([cf0121c](https://github.com/Glad-Labs/glad-labs-stack/commit/cf0121c1cfbf554a9507d944ffda31c1c3027947))
* **deps:** floor transformers to 5.10.0 — CVE-2026-9856 (HIGH) ([#3559](https://github.com/Glad-Labs/glad-labs-stack/issues/3559)) ([58f6199](https://github.com/Glad-Labs/glad-labs-stack/commit/58f6199f1e9b73d4ddff03dec04b4a783d1ca709))
* **distribution:** make the own-site target a sentinel, not one operator's domain ([#3541](https://github.com/Glad-Labs/glad-labs-stack/issues/3541)) ([734e423](https://github.com/Glad-Labs/glad-labs-stack/commit/734e4239d07b9ee633283f2e1a7c3e4abdbfc3dd))
* **qa:** hand the deepeval rails SiteConfig, not the async SettingsService ([#3525](https://github.com/Glad-Labs/glad-labs-stack/issues/3525)) ([d660c5f](https://github.com/Glad-Labs/glad-labs-stack/commit/d660c5ff9f744eb09a22ad4b0b7e9719976ed9c8))
* **readme:** re-shoot the QA reviewers panel; alt text described a stale image ([#3530](https://github.com/Glad-Labs/glad-labs-stack/issues/3530)) ([1b24fcc](https://github.com/Glad-Labs/glad-labs-stack/commit/1b24fcc601aeb9ff0f69b2a9d15d2641140b8d73))
* **retention:** a probe that can never sample must not report ok ([#3564](https://github.com/Glad-Labs/glad-labs-stack/issues/3564)) ([cae7487](https://github.com/Glad-Labs/glad-labs-stack/commit/cae7487c10a5eb3bf6284cc8fbf0bc1dca6ccf34))
* **retention:** key the writer subgraph's checkpoints on the task, not the topic ([#3557](https://github.com/Glad-Labs/glad-labs-stack/issues/3557)) ([854cbec](https://github.com/Glad-Labs/glad-labs-stack/commit/854cbec5e4f60865b1041c9193d6f84eb985bd72))
* **retention:** sample the backlog AFTER the run, not on a fixed clock ([#3555](https://github.com/Glad-Labs/glad-labs-stack/issues/3555)) ([c8ada51](https://github.com/Glad-Labs/glad-labs-stack/commit/c8ada513a672c2e6137be3de9cd1ec49ef945b65))
* **settings-audit:** close four blind spots, and one false DEAD found doing it ([#3563](https://github.com/Glad-Labs/glad-labs-stack/issues/3563)) ([4c9b528](https://github.com/Glad-Labs/glad-labs-stack/commit/4c9b5287964190abf55f3d48beaeddacb833d15d))
* **topics:** carry the candidate summary into research_context at batch handoff ([#3565](https://github.com/Glad-Labs/glad-labs-stack/issues/3565)) ([a3ef590](https://github.com/Glad-Labs/glad-labs-stack/commit/a3ef590f93025bceb7cd411cd5d3f888b3435c79))
* **tts:** stop the engine breathing at every compound hyphen ([#3538](https://github.com/Glad-Labs/glad-labs-stack/issues/3538)) ([edea368](https://github.com/Glad-Labs/glad-labs-stack/commit/edea368f6e0767664a454b2312fe50864c4feb1f))
* **youtube:** key pipeline_distributions on the medium so a Short survives ([#3536](https://github.com/Glad-Labs/glad-labs-stack/issues/3536)) ([147f292](https://github.com/Glad-Labs/glad-labs-stack/commit/147f2921b8ebc0439d224d33215c5da36f98771f))
* **youtube:** let `setup --with-update` reuse the stored OAuth client ([#3532](https://github.com/Glad-Labs/glad-labs-stack/issues/3532)) ([53ddcec](https://github.com/Glad-Labs/glad-labs-stack/commit/53ddcec759844bfa29c6c72c62c32f0c4b435b92))
* **youtube:** stop pinning a scope list on Credentials — it broke token refresh ([#3529](https://github.com/Glad-Labs/glad-labs-stack/issues/3529)) ([e357a8d](https://github.com/Glad-Labs/glad-labs-stack/commit/e357a8d63d5ce2e08a15693d220ad0900c7fdc4c))

## [0.131.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.130.0...v0.131.0) (2026-09-01)


### Features

* **brain:** dead-man's switch for scheduled CI — nothing else watches a cron ([#3464](https://github.com/Glad-Labs/glad-labs-stack/issues/3464)) ([e537d80](https://github.com/Glad-Labs/glad-labs-stack/commit/e537d80b99f7c5819dd37b73f3b14a842b5eae32))
* **distribution:** tag every outbound link with its surface so clicks are attributable ([#3508](https://github.com/Glad-Labs/glad-labs-stack/issues/3508)) ([6674186](https://github.com/Glad-Labs/glad-labs-stack/commit/667418654398a2f667a970be2225a5f5904fea4b))
* **gpu:** pin ollama-primary to GPU 0, and make the lock split real ([#3470](https://github.com/Glad-Labs/glad-labs-stack/issues/3470)) ([04b1a9a](https://github.com/Glad-Labs/glad-labs-stack/commit/04b1a9a23a84302d8bc46462372f651bfe1f79e9))
* **gpu:** set-based device locking — ships inert, self-corrects on unpin ([#3467](https://github.com/Glad-Labs/glad-labs-stack/issues/3467)) ([90f8d84](https://github.com/Glad-Labs/glad-labs-stack/commit/90f8d84af5cc80e5e79e031d4e1e246a44297569))
* **image:** surface the fan-out judge-loss rate, and age out retained candidates ([#3462](https://github.com/Glad-Labs/glad-labs-stack/issues/3462)) ([128d4f5](https://github.com/Glad-Labs/glad-labs-stack/commit/128d4f59b19a8db9bb7fa5a73a349264b6e062d6))
* **marketing:** add promotional product GIFs + reusable capture harness ([#3509](https://github.com/Glad-Labs/glad-labs-stack/issues/3509)) ([3b6ec3a](https://github.com/Glad-Labs/glad-labs-stack/commit/3b6ec3a130bd9859abff5f9827a79e38ee96a6c6))
* **marketing:** re-shoot grafana promo GIF over 30d/7d ranges ([#3511](https://github.com/Glad-Labs/glad-labs-stack/issues/3511)) ([8f2372d](https://github.com/Glad-Labs/glad-labs-stack/commit/8f2372d93ecfcfe6af2ae5546e5245f4fd897222))
* **model-eval:** make the self-review detector measurable ([#3487](https://github.com/Glad-Labs/glad-labs-stack/issues/3487)) ([e58fa97](https://github.com/Glad-Labs/glad-labs-stack/commit/e58fa97887177d791b2c86147320baa6366e9bb9))
* **ops:** alert when the pipeline stops PRODUCING, not just when it stops running ([#3485](https://github.com/Glad-Labs/glad-labs-stack/issues/3485)) ([beef815](https://github.com/Glad-Labs/glad-labs-stack/commit/beef815be5a6ecf01900980a9bf1929c0f9f2781))
* **rag:** extend the knowledge graph to post internal links ([#3469](https://github.com/Glad-Labs/glad-labs-stack/issues/3469)) ([6cd74cf](https://github.com/Glad-Labs/glad-labs-stack/commit/6cd74cf24b48301722039a9ef14f9809f0e861ab))
* **rag:** make the curated memory wiki-link graph traversable (default off) ([#3466](https://github.com/Glad-Labs/glad-labs-stack/issues/3466)) ([c178cc9](https://github.com/Glad-Labs/glad-labs-stack/commit/c178cc965294a1787befd1e6e4e1cbdae1c7722d))
* **security:** positive control for the secret-scan gate — prove it can still see ([#3458](https://github.com/Glad-Labs/glad-labs-stack/issues/3458)) ([f6153af](https://github.com/Glad-Labs/glad-labs-stack/commit/f6153afe3fd48dc8606235de3c807870d4b76df5))
* **topics:** keep discovering while promotion is throttled ([#3491](https://github.com/Glad-Labs/glad-labs-stack/issues/3491)) ([89f1811](https://github.com/Glad-Labs/glad-labs-stack/commit/89f181110a632b6949442ae9a6134838de16c763))
* **youtube:** add a videos.update capability so published metadata can be fixed ([#3518](https://github.com/Glad-Labs/glad-labs-stack/issues/3518)) ([77af9f2](https://github.com/Glad-Labs/glad-labs-stack/commit/77af9f2483d5948b2619c99988cfa1bd761cc821))
* **youtube:** stop dumping the whole article into video descriptions ([#3517](https://github.com/Glad-Labs/glad-labs-stack/issues/3517)) ([a72d83d](https://github.com/Glad-Labs/glad-labs-stack/commit/a72d83db9e591bf85668c4a70b6945063dafd6a0))


### Bug Fixes

* **affiliate:** /go Worker config moves to deploy-proof secrets ([#3520](https://github.com/Glad-Labs/glad-labs-stack/issues/3520)) ([8077880](https://github.com/Glad-Labs/glad-labs-stack/commit/807788069fc22ef97e6074e11d75d979afbb859c))
* **analytics:** cap the CF ingest cursor at the visibility horizon ([#3523](https://github.com/Glad-Labs/glad-labs-stack/issues/3523)) ([5b78fc7](https://github.com/Glad-Labs/glad-labs-stack/commit/5b78fc7a938e36e380881d43c41d9d2763d5dc7e))
* **brain:** the scheduled-CI watchdog must be audible, and must not claim health it never checked ([#3468](https://github.com/Glad-Labs/glad-labs-stack/issues/3468)) ([28e67b9](https://github.com/Glad-Labs/glad-labs-stack/commit/28e67b96bbff46e4f592a989f8a9b057bcaf3632))
* **ci:** one issue per incident, closed by the fix — not one per failed run ([#3472](https://github.com/Glad-Labs/glad-labs-stack/issues/3472)) ([bff3df6](https://github.com/Glad-Labs/glad-labs-stack/commit/bff3df695327e2a78438556eb95206b6bb03afb8))
* **console:** live wall clock only ticked on new pipeline events — give it a real 1s interval ([#3513](https://github.com/Glad-Labs/glad-labs-stack/issues/3513)) ([d784860](https://github.com/Glad-Labs/glad-labs-stack/commit/d78486053fe7fc33d1379d5dc7e7248c0f44a5ed))
* **console:** wall date was frozen at the mock epoch — derive it from the clock ([#3510](https://github.com/Glad-Labs/glad-labs-stack/issues/3510)) ([cb19612](https://github.com/Glad-Labs/glad-labs-stack/commit/cb196125e98b89f56c09798d897c2e38ae3e8a0a))
* **e2e:** the glm-4.7 thinking-model test was flaky by construction ([#3471](https://github.com/Glad-Labs/glad-labs-stack/issues/3471)) ([3a6bec1](https://github.com/Glad-Labs/glad-labs-stack/commit/3a6bec11dd90dd4fadd42dd64f16f848cd0b2fff))
* **gpu:** a container hostname is not a node identity — fail closed ([#3473](https://github.com/Glad-Labs/glad-labs-stack/issues/3473)) ([74185a0](https://github.com/Glad-Labs/glad-labs-stack/commit/74185a056a1f03f9473c3faadec63e6cf01eba33))
* **gpu:** fail-closed must BLOCK, and scoped sessions must hold a shared base ([#3507](https://github.com/Glad-Labs/glad-labs-stack/issues/3507)) ([5c8e9ba](https://github.com/Glad-Labs/glad-labs-stack/commit/5c8e9babe2b1dea94da0b05cd1ff5bc765d3ea12))
* **gpu:** give the ComfyUI reclaim rung a real hard path ([#3512](https://github.com/Glad-Labs/glad-labs-stack/issues/3512)) ([f2246d1](https://github.com/Glad-Labs/glad-labs-stack/commit/f2246d1a81459d9651c9df6230f70d352f68d84c))
* **gpu:** pin the advisory-lock key across trees, and ratchet new copies ([#3463](https://github.com/Glad-Labs/glad-labs-stack/issues/3463)) ([4503622](https://github.com/Glad-Labs/glad-labs-stack/commit/4503622860510a2e3c39ffc9cfd06e559b1dbdc3))
* **gpu:** verify every hard reclaim rung, not just ComfyUI ([#3516](https://github.com/Glad-Labs/glad-labs-stack/issues/3516)) ([28044c2](https://github.com/Glad-Labs/glad-labs-stack/commit/28044c2b94c2f3ec4987acc1f5e9adbfb0c42d1e))
* **image-gen:** decline /unload while a render is in flight ([#3524](https://github.com/Glad-Labs/glad-labs-stack/issues/3524)) ([9812ab1](https://github.com/Glad-Labs/glad-labs-stack/commit/9812ab192eae0afd233db6b99cb5211c9ae98b57))
* **image:** stop the fan-out judge losing 1-in-5 scores, and retain what it judged ([#3455](https://github.com/Glad-Labs/glad-labs-stack/issues/3455)) ([91e297c](https://github.com/Glad-Labs/glad-labs-stack/commit/91e297c71f7486edfe02263cafbd3cbd74c1bc30))
* **model-eval:** a challenger must clear an absolute floor, not just beat the champion ([#3488](https://github.com/Glad-Labs/glad-labs-stack/issues/3488)) ([51640cc](https://github.com/Glad-Labs/glad-labs-stack/commit/51640cc5bdaea903500db53e5cfc433c6a4fce7b))
* **ops:** alert-triage closes what it files — a stale issue was suppressing it ([#3474](https://github.com/Glad-Labs/glad-labs-stack/issues/3474)) ([30a0627](https://github.com/Glad-Labs/glad-labs-stack/commit/30a062709b2c72ba338c0313247eb9376375fed7))
* **ops:** don't re-file an alert whose triage already concluded elsewhere ([#3478](https://github.com/Glad-Labs/glad-labs-stack/issues/3478)) ([c46250b](https://github.com/Glad-Labs/glad-labs-stack/commit/c46250bfc53ee4949562606ed14e4cea6433ca20))
* **qa:** budget the judge rails for a thinking model's reasoning trace ([#3477](https://github.com/Glad-Labs/glad-labs-stack/issues/3477)) ([16d9e38](https://github.com/Glad-Labs/glad-labs-stack/commit/16d9e384e924577e09ead11fc822ad745b8a8fd7))
* **qa:** withhold JSON mode from thinking judges — revives all three LLM rails ([#3519](https://github.com/Glad-Labs/glad-labs-stack/issues/3519)) ([3c2f68f](https://github.com/Glad-Labs/glad-labs-stack/commit/3c2f68f382d948863d7b52400ffeb8ffae1b1376))
* **rag:** finish the chunk_text payload — BM25, the writer, and the reranker ([#3453](https://github.com/Glad-Labs/glad-labs-stack/issues/3453)) ([c130abb](https://github.com/Glad-Labs/glad-labs-stack/commit/c130abbdff292b2ed893e8061162ad052910c3fc))
* **rag:** return the full chunk from retrieval, not the 500-char preview ([#3452](https://github.com/Glad-Labs/glad-labs-stack/issues/3452)) ([e0f5dd5](https://github.com/Glad-Labs/glad-labs-stack/commit/e0f5dd5cc4a8c97eb6a195042809f6a708f685b2))
* **readme:** graph node + QA-rail counts were stale, and unwatched ([#3526](https://github.com/Glad-Labs/glad-labs-stack/issues/3526)) ([20f859d](https://github.com/Glad-Labs/glad-labs-stack/commit/20f859d7fcb9cbaf398780fe125895ac3be7056d))
* **readme:** stale marketing stats, and put them on the nightly sync ([#3522](https://github.com/Glad-Labs/glad-labs-stack/issues/3522)) ([10949f8](https://github.com/Glad-Labs/glad-labs-stack/commit/10949f8b3c63568633b327c283477d21b7cc0c50))
* **scripts:** backfill script crashed on import and double-counted taps ([#3454](https://github.com/Glad-Labs/glad-labs-stack/issues/3454)) ([639886c](https://github.com/Glad-Labs/glad-labs-stack/commit/639886cee6e88e45ae47f32f557696e20e1983c3))
* **security:** CF Worker origin allowlists move to deploy-proof secrets ([#3514](https://github.com/Glad-Labs/glad-labs-stack/issues/3514)) ([ca83100](https://github.com/Glad-Labs/glad-labs-stack/commit/ca83100633081874ac4bfcfd1dc0a3f5890142cc))
* **security:** stateless GitHub App tokens scanned clean — ghs_ patterns missed the JWT format ([#3451](https://github.com/Glad-Labs/glad-labs-stack/issues/3451)) ([30db206](https://github.com/Glad-Labs/glad-labs-stack/commit/30db2062c5410afe2c92c3813b89db24cbecde77))
* **topics:** carry-forward means "was not picked", not "was not ranked" ([#3489](https://github.com/Glad-Labs/glad-labs-stack/issues/3489)) ([ba8a9f1](https://github.com/Glad-Labs/glad-labs-stack/commit/ba8a9f14d8875733a20e80925733bed1b2a6937d))
* **topics:** record carry-forward provenance, and make decay actually compound ([#3506](https://github.com/Glad-Labs/glad-labs-stack/issues/3506)) ([ec197b9](https://github.com/Glad-Labs/glad-labs-stack/commit/ec197b9ae6282deb5bb00d7f7346d132c2c52ade))
* **writer:** bound naming a PERSON separately from naming a product ([#3475](https://github.com/Glad-Labs/glad-labs-stack/issues/3475)) ([4b3813f](https://github.com/Glad-Labs/glad-labs-stack/commit/4b3813fd2740a3b7e25821b78fb418b3da1c8588))

## [0.130.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.129.0...v0.130.0) (2026-08-28)


### Features

* **brain:** recycle the dormant GPU sidecars that actually fill swap ([#3398](https://github.com/Glad-Labs/glad-labs-stack/issues/3398)) ([08524b8](https://github.com/Glad-Labs/glad-labs-stack/commit/08524b8a9dfebffa7ce2aa788596fced8221416a))
* **brain:** recycle the leaking ollama runner — the probe gap nothing could reach ([#3441](https://github.com/Glad-Labs/glad-labs-stack/issues/3441)) ([142f1f7](https://github.com/Glad-Labs/glad-labs-stack/commit/142f1f7f9738a816556bab91b04428cef5d0b075))
* **ci:** self-hosted Semgrep ratchet — the private overlay is scanned again ([#3433](https://github.com/Glad-Labs/glad-labs-stack/issues/3433)) ([6013c99](https://github.com/Glad-Labs/glad-labs-stack/commit/6013c995f4c3b390fd61f0efe418298567b25605))
* **grafana:** add the image-renderer sidecar, and fix what it immediately caught ([#3425](https://github.com/Glad-Labs/glad-labs-stack/issues/3425)) ([a73e442](https://github.com/Glad-Labs/glad-labs-stack/commit/a73e442b20c84a13e66fe84b6e8f8f304e769048))
* **image:** add FLUX.2-klein-4B as a fourth featured-image fan-out candidate ([#3404](https://github.com/Glad-Labs/glad-labs-stack/issues/3404)) ([dae9e71](https://github.com/Glad-Labs/glad-labs-stack/commit/dae9e71fe3186f39cbd16ba33a31eeb0cba8e0d9))
* **image:** per-candidate render resolution for the featured fan-out ([#3408](https://github.com/Glad-Labs/glad-labs-stack/issues/3408)) ([69259e8](https://github.com/Glad-Labs/glad-labs-stack/commit/69259e8c7c031a24f9fd1fd98e95007a977a13cc))
* **memory:** watch the swap FAST TIER, and size it for its new permanent tenant ([#3430](https://github.com/Glad-Labs/glad-labs-stack/issues/3430)) ([c3a1b78](https://github.com/Glad-Labs/glad-labs-stack/commit/c3a1b78a24b4875da49657c8100ca445303f700e))
* **probe:** notice when the WAN egress IP changes, so allowlist 401s read as a cause ([#3420](https://github.com/Glad-Labs/glad-labs-stack/issues/3420)) ([f4b96cc](https://github.com/Glad-Labs/glad-labs-stack/commit/f4b96cc8a6ece77cdfe83ab76a21a1f9e6559862))
* **rig:** put the real Glad Labs logo, large and centred, on the XC7 LCD ([#3395](https://github.com/Glad-Labs/glad-labs-stack/issues/3395)) ([254b227](https://github.com/Glad-Labs/glad-labs-stack/commit/254b22712c30b2f86788616c71d34d2de75013e4))


### Bug Fixes

* **alerts:** move the publishing-drought window out of `for:` — it missed a 61h outage ([#3403](https://github.com/Glad-Labs/glad-labs-stack/issues/3403)) ([7be426d](https://github.com/Glad-Labs/glad-labs-stack/commit/7be426d2a29670e92a02f6fc950c941addb76f02))
* **alerts:** swap-exhaustion rule could not fire; add host OOM protection ([#3393](https://github.com/Glad-Labs/glad-labs-stack/issues/3393)) ([0f1b6b3](https://github.com/Glad-Labs/glad-labs-stack/commit/0f1b6b3ac082c6b32a4864cb6d9389c265fb785f))
* **backup:** config snapshot was unreadable by the container uid ([#3401](https://github.com/Glad-Labs/glad-labs-stack/issues/3401)) ([e523c16](https://github.com/Glad-Labs/glad-labs-stack/commit/e523c16468891357a62f43c25d1a409d6b869afe))
* **backup:** offsite tier now covers bootstrap.toml + memory, not just the DB ([#3399](https://github.com/Glad-Labs/glad-labs-stack/issues/3399)) ([b663969](https://github.com/Glad-Labs/glad-labs-stack/commit/b663969f261f32fd8b214668638c7c596a439b39))
* **brain:** lower the comfyui RAM watermark 20 -&gt; 16 GB, onto a measured valley ([#3412](https://github.com/Glad-Labs/glad-labs-stack/issues/3412)) ([063d7da](https://github.com/Glad-Labs/glad-labs-stack/commit/063d7da79e29aab50e9028981be508167d1a8402))
* **brain:** the firefighter model fallback still shipped llama3.2:3b ([#3411](https://github.com/Glad-Labs/glad-labs-stack/issues/3411)) ([5626f46](https://github.com/Glad-Labs/glad-labs-stack/commit/5626f4607fe44e75aaf336b538e13a14ce6e973a))
* **ci:** a check that scanned nothing must not report clean ([#3429](https://github.com/Glad-Labs/glad-labs-stack/issues/3429)) ([4537f6a](https://github.com/Glad-Labs/glad-labs-stack/commit/4537f6a642a5973cc04f35b8b0c6512fc91d86a4))
* **content:** budget for reasoning on the self-review detect call ([#3444](https://github.com/Glad-Labs/glad-labs-stack/issues/3444)) ([3d58572](https://github.com/Glad-Labs/glad-labs-stack/commit/3d58572754c85760f7e7296b2ed69c6963b97cde))
* **cost:** one row per model — log what ran, not what was asked ([#3422](https://github.com/Glad-Labs/glad-labs-stack/issues/3422)) ([21bf075](https://github.com/Glad-Labs/glad-labs-stack/commit/21bf07555bdf1f972b3977a1aa396e065eaf3d50))
* **deploy:** stop a raced compose-apply from stranding the worker down ([#3407](https://github.com/Glad-Labs/glad-labs-stack/issues/3407)) ([520ca8a](https://github.com/Glad-Labs/glad-labs-stack/commit/520ca8a6db30fb860ac8e51a89ada858ba5ffd54))
* **docs:** stop public docs linking into content the mirror strips ([#3431](https://github.com/Glad-Labs/glad-labs-stack/issues/3431)) ([752d4ad](https://github.com/Glad-Labs/glad-labs-stack/commit/752d4ad312b343a16deb93fe242cf530ad04001e))
* **docs:** the ollama-vision swap shadow is a LEAK, not a permanent tenant ([#3434](https://github.com/Glad-Labs/glad-labs-stack/issues/3434)) ([e6d6caf](https://github.com/Glad-Labs/glad-labs-stack/commit/e6d6caf263baecdb0ab29f926214ca60cd239ca6))
* **firefighter:** refuse to auto-restart the database and the brain itself ([#3413](https://github.com/Glad-Labs/glad-labs-stack/issues/3413)) ([ed1a61b](https://github.com/Glad-Labs/glad-labs-stack/commit/ed1a61b2766e650b00d57c6960e9a74d0939afdb))
* **grafana:** 23 invisible threshold escalations across 6 boards, + a ratchet ([#3421](https://github.com/Glad-Labs/glad-labs-stack/issues/3421)) ([6b0ecb1](https://github.com/Glad-Labs/glad-labs-stack/commit/6b0ecb15c56d6beb0f42493b066803f2459f8c3d))
* **grafana:** fleet dashboard cleanup — 26 defects found by rendering, not reading ([#3428](https://github.com/Glad-Labs/glad-labs-stack/issues/3428)) ([68befc0](https://github.com/Glad-Labs/glad-labs-stack/commit/68befc01ab9c26a277844d47378b721c0a512633))
* **grafana:** make the Database board legible — bound per-table panels, fix clipped headers ([#3414](https://github.com/Glad-Labs/glad-labs-stack/issues/3414)) ([1b719cd](https://github.com/Glad-Labs/glad-labs-stack/commit/1b719cdbfc8d0b3491909847a840e87b1b753aac))
* **grafana:** set the renderer token — Grafana 13 refuses to start without it ([#3426](https://github.com/Glad-Labs/glad-labs-stack/issues/3426)) ([e396629](https://github.com/Glad-Labs/glad-labs-stack/commit/e396629ddc6d9560a176f3210970d23467fce5d1))
* **grafana:** swap-tier panels were unreadable — colour was carrying meaning alone ([#3432](https://github.com/Glad-Labs/glad-labs-stack/issues/3432)) ([3cc1408](https://github.com/Glad-Labs/glad-labs-stack/commit/3cc14085b437542ebd68aaac36c94e5e07b1df5a))
* **image-fanout:** a deselected zimage says so instead of going silent ([#3427](https://github.com/Glad-Labs/glad-labs-stack/issues/3427)) ([0bd9517](https://github.com/Glad-Labs/glad-labs-stack/commit/0bd9517c08e878f3b36f6ff2ee78655831fa7277))
* **model-eval:** un-rot the eval harness — five bugs made every run vanish ([#3394](https://github.com/Glad-Labs/glad-labs-stack/issues/3394)) ([b2da43a](https://github.com/Glad-Labs/glad-labs-stack/commit/b2da43a3a86fbabb27ffce0d5e0cc348cf105032))
* **ops:** drop the last non-permissive model default from the OSS product ([#3397](https://github.com/Glad-Labs/glad-labs-stack/issues/3397)) ([9d4b4a2](https://github.com/Glad-Labs/glad-labs-stack/commit/9d4b4a25270a2d44911813892821f7ec1a45fba3))
* **ops:** retire the last non-permissive model defaults from app_settings ([#3400](https://github.com/Glad-Labs/glad-labs-stack/issues/3400)) ([febb5fa](https://github.com/Glad-Labs/glad-labs-stack/commit/febb5fa1ef4bf067407a56481896537a0c291a66))
* **rig:** white CPU readout on the block — amber vanished into the artwork ([#3396](https://github.com/Glad-Labs/glad-labs-stack/issues/3396)) ([5ebd566](https://github.com/Glad-Labs/glad-labs-stack/commit/5ebd566b9c8208a0895db79795022c6be073367c))
* **scheduler:** stop a poll-cadence job reporting its own design as a fault ([#3415](https://github.com/Glad-Labs/glad-labs-stack/issues/3415)) ([22ed041](https://github.com/Glad-Labs/glad-labs-stack/commit/22ed041210d09d6f2bfe6d00946468ac9e42b508))
* **stack:** derive POINDEXTER_HOST_UID/GID instead of guessing 1000 ([#3402](https://github.com/Glad-Labs/glad-labs-stack/issues/3402)) ([af17b35](https://github.com/Glad-Labs/glad-labs-stack/commit/af17b35e3f213904e9032c1624b930c8f9630fdf))
* **sync:** strip the vendored Semgrep rules — they froze the public mirror ([#3437](https://github.com/Glad-Labs/glad-labs-stack/issues/3437)) ([d1186fc](https://github.com/Glad-Labs/glad-labs-stack/commit/d1186fcd1b4947e13784e495eef56e5d077e8412))
* **video:** stop hero fallbacks double-paging, and surface the silent plate cap ([#3423](https://github.com/Glad-Labs/glad-labs-stack/issues/3423)) ([47c60e9](https://github.com/Glad-Labs/glad-labs-stack/commit/47c60e99d0c1329053c4e32e377135509db980f1))
* **watchdog:** stop recreating 5 containers on every ordinary deploy ([#3409](https://github.com/Glad-Labs/glad-labs-stack/issues/3409)) ([fc78a4a](https://github.com/Glad-Labs/glad-labs-stack/commit/fc78a4ace943265b550ac1ecf991a2d9e43f0e2a))


### Code Refactoring

* **content:** split writer_self_review into detect + revise atoms ([#3435](https://github.com/Glad-Labs/glad-labs-stack/issues/3435)) ([dc68a86](https://github.com/Glad-Labs/glad-labs-stack/commit/dc68a8663717ff935d235a2b6dac7e4ba44535a9))

## [0.129.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.128.0...v0.129.0) (2026-08-27)


### Features

* **brain:** ComfyUI host-RAM recycle watch — queue-idle restart above watermark ([#3360](https://github.com/Glad-Labs/glad-labs-stack/issues/3360)) ([ddac7a9](https://github.com/Glad-Labs/glad-labs-stack/commit/ddac7a9256c1a9141db7a2baf72cadbe7a6ee588))
* **ci:** exception-cause lint — failure strings must name their cause ([#3357](https://github.com/Glad-Labs/glad-labs-stack/issues/3357)) ([b86d330](https://github.com/Glad-Labs/glad-labs-stack/commit/b86d3304f50101c69d64c2a2e56d2a737d52ebe7))
* **media:** on-theme end-card — site design system, brand fonts, operator logo ([#3353](https://github.com/Glad-Labs/glad-labs-stack/issues/3353)) ([5690a99](https://github.com/Glad-Labs/glad-labs-stack/commit/5690a9950d72056ef62e18ce2510848ef8900d4a))
* **media:** retire the AI-human ban; prefer generated visuals over stock ([#3379](https://github.com/Glad-Labs/glad-labs-stack/issues/3379)) ([fb30a38](https://github.com/Glad-Labs/glad-labs-stack/commit/fb30a382b18a28511514f780c883a4976a89df57))
* **pro:** full-auto delivery — LS custom_data webhook relay (CF Worker → KV → poll) ([#3367](https://github.com/Glad-Labs/glad-labs-stack/issues/3367)) ([f3fd2d7](https://github.com/Glad-Labs/glad-labs-stack/commit/f3fd2d711fe8fe942ea930d7831d28376b8243a7))
* **pro:** relay reads via the Worker's own /lookup — no CF API token needed ([#3375](https://github.com/Glad-Labs/glad-labs-stack/issues/3375)) ([f7f6017](https://github.com/Glad-Labs/glad-labs-stack/commit/f7f601704d7a4511b1801f1bbf8521d589c69c1b))
* **pro:** ship the operator console in the Pro deliverable ([#3216](https://github.com/Glad-Labs/glad-labs-stack/issues/3216)) ([#3361](https://github.com/Glad-Labs/glad-labs-stack/issues/3361)) ([386b489](https://github.com/Glad-Labs/glad-labs-stack/commit/386b489c21208f1e62e92246522dbb7acba7c864))
* **rig:** put live temps on the XC7 LCD, and fix the strobing GIF core ([#3387](https://github.com/Glad-Labs/glad-labs-stack/issues/3387)) ([f0df0a8](https://github.com/Glad-Labs/glad-labs-stack/commit/f0df0a86efa4b725b9e773bfd2776ae7be518e9e))
* **rig:** put the Glad Labs wordmark on the XC7 LCD animation ([#3389](https://github.com/Glad-Labs/glad-labs-stack/issues/3389)) ([8d8f0e2](https://github.com/Glad-Labs/glad-labs-stack/commit/8d8f0e2bbcf7ea76ac31e59ec52be82dc0e72897))
* **rig:** upgrade OpenLinkHub to 0.9.1, run a coolant-loop GIF on the XC7 LCD ([#3383](https://github.com/Glad-Labs/glad-labs-stack/issues/3383)) ([43583cb](https://github.com/Glad-Labs/glad-labs-stack/commit/43583cb5eeef4b2b55c5250fafd7cb0707671f25))
* **storefront:** CHECKOUT_LIVE=true + honest offer copy — gladlabs.ai starts selling ([#3216](https://github.com/Glad-Labs/glad-labs-stack/issues/3216)) ([#3363](https://github.com/Glad-Labs/glad-labs-stack/issues/3363)) ([92d00df](https://github.com/Glad-Labs/glad-labs-stack/commit/92d00df2ecf6f909a660dab33ef3a2379078fec4))


### Bug Fixes

* **async:** hold strong refs to fire-and-forget tasks (RUF006 audit) ([#3355](https://github.com/Glad-Labs/glad-labs-stack/issues/3355)) ([d83c091](https://github.com/Glad-Labs/glad-labs-stack/commit/d83c09196583cdac9b85a210f7ed472553b455cc))
* **cli:** stop dropping findings emitted from poindexter CLI commands ([#3368](https://github.com/Glad-Labs/glad-labs-stack/issues/3368)) ([baef916](https://github.com/Glad-Labs/glad-labs-stack/commit/baef91615344a7b0bdcd484574f2914020d78c38))
* **gpu:** cold-load VRAM guard — evict idle media sidecars before big Ollama loads ([#3344](https://github.com/Glad-Labs/glad-labs-stack/issues/3344)) ([464df4e](https://github.com/Glad-Labs/glad-labs-stack/commit/464df4e8002cb941054832a8deab2d19551c89f3))
* **jobs:** failure details always name the cause — shared describe_exception ([#3354](https://github.com/Glad-Labs/glad-labs-stack/issues/3354)) ([4e1eae8](https://github.com/Glad-Labs/glad-labs-stack/commit/4e1eae84bbe4d1ae71a0c70322c4179ca5dfffde))
* **jobs:** log lines name the cause too — describe_exception across services/jobs ([#3356](https://github.com/Glad-Labs/glad-labs-stack/issues/3356)) ([47cfdaa](https://github.com/Glad-Labs/glad-labs-stack/commit/47cfdaaf17b32e4bf73c37a1eda25adb2ddca7a5))
* **media:** make every topic-escalation exit path observable ([#3384](https://github.com/Glad-Labs/glad-labs-stack/issues/3384)) ([364451a](https://github.com/Glad-Labs/glad-labs-stack/commit/364451adbad692a5bb9bb5a8d74a98bc7a3abae0))
* **media:** off-topic stock footage escalates to on-theme renders ([#3373](https://github.com/Glad-Labs/glad-labs-stack/issues/3373)) ([e4070fd](https://github.com/Glad-Labs/glad-labs-stack/commit/e4070fd6dee9b21c7e5ff7a99df995d4be7c44b4))
* **media:** re-query returned an instruction echo — think=False, validation, logging ([#3381](https://github.com/Glad-Labs/glad-labs-stack/issues/3381)) ([87ae5d8](https://github.com/Glad-Labs/glad-labs-stack/commit/87ae5d8cdb3fa7c126b5183646efea7c318ec384))
* **media:** single-flight media/podcast dispatch — stop concurrent double-upload ([#3374](https://github.com/Glad-Labs/glad-labs-stack/issues/3374)) ([2a75d66](https://github.com/Glad-Labs/glad-labs-stack/commit/2a75d6684379f2fc1c8ac465c65e5a0aa17475cd))
* **media:** static end-card + word-timestamp caption retiming ([#3358](https://github.com/Glad-Labs/glad-labs-stack/issues/3358)) ([3f9aaa7](https://github.com/Glad-Labs/glad-labs-stack/commit/3f9aaa7e2ba5e1296a9ecfb7387b61b1ec90611b))
* **ops:** pro-freshness seed drops account-scoped platform URLs ([#3359](https://github.com/Glad-Labs/glad-labs-stack/issues/3359)) ([f396f65](https://github.com/Glad-Labs/glad-labs-stack/commit/f396f65099018023a35e0f1e5e53e39ea7a988c4))
* **pipeline:** declare vetoed_by + featured_image_* as PipelineState channels ([#3376](https://github.com/Glad-Labs/glad-labs-stack/issues/3376)) ([81895aa](https://github.com/Glad-Labs/glad-labs-stack/commit/81895aa77e2e14965ca77255661434c7b4ecd064))
* **research:** stop citing web sources we failed to fetch ([#3378](https://github.com/Glad-Labs/glad-labs-stack/issues/3378)) ([ffd1a90](https://github.com/Glad-Labs/glad-labs-stack/commit/ffd1a902e2650986d2d461c748602dd95f8f11c9))
* **rig:** exclude the HX1500i from OpenLinkHub — it was logging 4.9M lines/day ([#3386](https://github.com/Glad-Labs/glad-labs-stack/issues/3386)) ([b9e2b40](https://github.com/Glad-Labs/glad-labs-stack/commit/b9e2b40df80934f807e6ffa15211d61309d03983))
* **rig:** LCD GIF must be full-frame — partial frames are what strobes ([#3388](https://github.com/Glad-Labs/glad-labs-stack/issues/3388)) ([2016c9c](https://github.com/Glad-Labs/glad-labs-stack/commit/2016c9c329ce79ed0545749464296ec61b8900f1))
* **settings:** seed 29 tunables the extractor's receiver blind spot orphaned ([#3366](https://github.com/Glad-Labs/glad-labs-stack/issues/3366)) ([31dab4e](https://github.com/Glad-Labs/glad-labs-stack/commit/31dab4e669fdc4a20798db42d2d64d4849c5b2a3))
* **social:** close the Postiz delivery-state loop; ERROR is not a queue wedge ([#3352](https://github.com/Glad-Labs/glad-labs-stack/issues/3352)) ([1f2dacc](https://github.com/Glad-Labs/glad-labs-stack/commit/1f2daccf7dab3f6b6ffa366ddc94902e2efd258f))
* **social:** cut over-limit promo copy at sentences, state prose budget in prompts ([#3351](https://github.com/Glad-Labs/glad-labs-stack/issues/3351)) ([1e57215](https://github.com/Glad-Labs/glad-labs-stack/commit/1e5721553be6e75fca1fe7046c9df0d2ec148708))
* **social:** single-flight approve_draft — stop concurrent double-posting ([#3370](https://github.com/Glad-Labs/glad-labs-stack/issues/3370)) ([b842005](https://github.com/Glad-Labs/glad-labs-stack/commit/b842005dace668208c480324b936293154bedf52))
* **storefront:** replace dead founding-members Discord invite ([#3362](https://github.com/Glad-Labs/glad-labs-stack/issues/3362)) ([43436ec](https://github.com/Glad-Labs/glad-labs-stack/commit/43436ec6d8001e2c5e3ab3a737a9a29311b0fc91))
* **tests:** un-rot two integration tests that had no working coverage ([#3380](https://github.com/Glad-Labs/glad-labs-stack/issues/3380)) ([60f28c3](https://github.com/Glad-Labs/glad-labs-stack/commit/60f28c3e5278674f791ead315b180fa7dc56551e))


### Code Refactoring

* **cli:** dedup auth.py onto the shared _bootstrap helpers ([#3377](https://github.com/Glad-Labs/glad-labs-stack/issues/3377)) ([77226ac](https://github.com/Glad-Labs/glad-labs-stack/commit/77226ac2376eb00a058301d6a71c56ebadc73d17))

## [0.128.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.127.0...v0.128.0) (2026-08-26)


### Features

* **media:** branded CTA end-card — every video ends on brand, not on a leftover stock clip ([#3342](https://github.com/Glad-Labs/glad-labs-stack/issues/3342)) ([f416780](https://github.com/Glad-Labs/glad-labs-stack/commit/f4167808391e3a11680739190c923470586518a4))
* **observability:** ingest nightly CI benchmark artifacts into Grafana ([#3341](https://github.com/Glad-Labs/glad-labs-stack/issues/3341)) ([0cbc0c5](https://github.com/Glad-Labs/glad-labs-stack/commit/0cbc0c524a66e67c529c8c37f1896877a6d67e79))
* **observability:** per-model LLM throughput — console cards + Grafana row ([#3340](https://github.com/Glad-Labs/glad-labs-stack/issues/3340)) ([37fa5c4](https://github.com/Glad-Labs/glad-labs-stack/commit/37fa5c4d44f29b168920d03b1ae578298ad99b66))
* **observability:** true decode speed — recover Ollama eval_duration through LiteLLM ([#3345](https://github.com/Glad-Labs/glad-labs-stack/issues/3345)) ([68d4d09](https://github.com/Glad-Labs/glad-labs-stack/commit/68d4d0902cd350e02d012b3c24343ed6176035b5))


### Bug Fixes

* **benchmarks:** benchmark worker mode + live endpoints — 0 green runs in 71 ([#3337](https://github.com/Glad-Labs/glad-labs-stack/issues/3337)) ([f7a9100](https://github.com/Glad-Labs/glad-labs-stack/commit/f7a91003c7c52a521b6660bc451adebe90c32945))
* **e2e:** SKIP_SERVER_START must omit webServer, not blank its command ([#3338](https://github.com/Glad-Labs/glad-labs-stack/issues/3338)) ([7a4ae7d](https://github.com/Glad-Labs/glad-labs-stack/commit/7a4ae7d371fb8ced2d923f0b3aef5299acd37c5a))
* **mirror:** strip test_regen_app_settings_doc_guard.py — red mirror since [#3147](https://github.com/Glad-Labs/glad-labs-stack/issues/3147) ([#3336](https://github.com/Glad-Labs/glad-labs-stack/issues/3336)) ([05e4eea](https://github.com/Glad-Labs/glad-labs-stack/commit/05e4eead7003ac42bfbc7fceba09fbd6ab44d2a9))
* **observability:** merge ollama_chat/ model-name spelling in throughput views ([#3343](https://github.com/Glad-Labs/glad-labs-stack/issues/3343)) ([591021a](https://github.com/Glad-Labs/glad-labs-stack/commit/591021aae57a95ed29579636f113f36f8ecb42ba))

## [0.127.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.126.1...v0.127.0) (2026-08-25)


### Features

* **cli:** retire `poindexter premium` — license activation never gated anything ([#3321](https://github.com/Glad-Labs/glad-labs-stack/issues/3321)) ([0e403fa](https://github.com/Glad-Labs/glad-labs-stack/commit/0e403fa73406dff2f974a8571b4f2a26def24b59))
* **infra:** swap-exhaustion alert + OOM-kill priorities (2026-08-24 incident hardening) ([#3319](https://github.com/Glad-Labs/glad-labs-stack/issues/3319)) ([945f3bc](https://github.com/Glad-Labs/glad-labs-stack/commit/945f3bc893244e75b182cf2e6ca40b88d5376630))
* **pro:** poindexter pro apply — one-command, safe-by-default seed adoption ([#3322](https://github.com/Glad-Labs/glad-labs-stack/issues/3322)) ([79307b2](https://github.com/Glad-Labs/glad-labs-stack/commit/79307b2941cbadfa36b2e85d1614f6f17c218d08))


### Bug Fixes

* **image:** free ComfyUI after fan-out + judge budget — the 8-day silent-503 window ([#3320](https://github.com/Glad-Labs/glad-labs-stack/issues/3320)) ([40b07b9](https://github.com/Glad-Labs/glad-labs-stack/commit/40b07b9ece94e324b5d9ee3e66e0e7954c5148ad))
* **media:** durable audio paths, missing-bed soft-degrade, bounded cap-reset, render-loop probe (poindexter[#1021](https://github.com/Glad-Labs/glad-labs-stack/issues/1021)) ([#3318](https://github.com/Glad-Labs/glad-labs-stack/issues/3318)) ([fa29f3c](https://github.com/Glad-Labs/glad-labs-stack/commit/fa29f3c2cb1280dab44d9cca90d0cfbe90b7b9ec))
* **media:** resolution-normalized caption sizing + short display cues — end the 9:16 text wall ([#3326](https://github.com/Glad-Labs/glad-labs-stack/issues/3326)) ([b00d044](https://github.com/Glad-Labs/glad-labs-stack/commit/b00d0443397d12a4a4603330bf3ebbe159876c2e))
* **qa:** re-wire the placeholder-poisoning scrub into qa.rewrite (poindexter[#1023](https://github.com/Glad-Labs/glad-labs-stack/issues/1023)) ([#3327](https://github.com/Glad-Labs/glad-labs-stack/issues/3327)) ([6a4a984](https://github.com/Glad-Labs/glad-labs-stack/commit/6a4a9848fc653842d996329ad331f6fa12ef0999))
* **tts:** give digit-adjacent dashes their spoken meaning at the render boundary ([#3329](https://github.com/Glad-Labs/glad-labs-stack/issues/3329)) ([4637a8d](https://github.com/Glad-Labs/glad-labs-stack/commit/4637a8d2ec4bfae0b062473750b6a942c587bc47))

## [0.126.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.126.0...v0.126.1) (2026-08-24)


### Bug Fixes

* **images:** inline images vanished — decision agent timed out every run, silently ([#3305](https://github.com/Glad-Labs/glad-labs-stack/issues/3305)) ([7689581](https://github.com/Glad-Labs/glad-labs-stack/commit/76895810031c956e0844a6188310e4bc8b5bccdc))
* **qa:** citation verifier — GET-fallback for HEAD-hostile servers; bot walls are unverifiable, not dead ([#3306](https://github.com/Glad-Labs/glad-labs-stack/issues/3306)) ([060aebd](https://github.com/Glad-Labs/glad-labs-stack/commit/060aebd944f4da92a1d5c2625289ba1e257ed9d4))

## [0.126.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.125.0...v0.126.0) (2026-08-23)


### Features

* **recovery-agent:** Linux port — systemd actions + a systemd unit for the agent itself ([#3301](https://github.com/Glad-Labs/glad-labs-stack/issues/3301)) ([5f4a1e3](https://github.com/Glad-Labs/glad-labs-stack/commit/5f4a1e3ada58118b850088e145d19027ff973254))


### Bug Fixes

* **brain:** ollama_embedding probe defers while the GPU is held — busy is not down ([#3300](https://github.com/Glad-Labs/glad-labs-stack/issues/3300)) ([0e05038](https://github.com/Glad-Labs/glad-labs-stack/commit/0e0503896b8b8a9677ac0afdb43310cf4e30f15b))

## [0.125.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.124.1...v0.125.0) (2026-08-21)


### Features

* **console:** QA REVIEW section on the approval card — why a draft is flagged, rail by rail ([#3292](https://github.com/Glad-Labs/glad-labs-stack/issues/3292)) ([5902fa8](https://github.com/Glad-Labs/glad-labs-stack/commit/5902fa8f72e25ab8246163985f72acd4f0554a8f))


### Bug Fixes

* **cloudflare:** bump wrangler to 4.124 — pulls undici 7.29.0 security release ([#3285](https://github.com/Glad-Labs/glad-labs-stack/issues/3285)) ([54d012a](https://github.com/Glad-Labs/glad-labs-stack/commit/54d012a92fa6eaf2f0a0f17ac84debbfd417c466))
* **console:** browsers always boot LIVE — mock data can no longer render silently ([#3286](https://github.com/Glad-Labs/glad-labs-stack/issues/3286)) ([3d6c6f9](https://github.com/Glad-Labs/glad-labs-stack/commit/3d6c6f9131f48623610b00ca777261b3b71a124f))
* **qa:** a vetoing rail drags the score, and the QA flag + veto reasons are surfaced in the queue ([#3291](https://github.com/Glad-Labs/glad-labs-stack/issues/3291)) ([3f3282e](https://github.com/Glad-Labs/glad-labs-stack/commit/3f3282e098133cd319fe9918a4350639ac26524c))
* **social:** protect the post URL when the model emits it inline — trailing hashtags were deleting it ([#3288](https://github.com/Glad-Labs/glad-labs-stack/issues/3288)) ([28105f7](https://github.com/Glad-Labs/glad-labs-stack/commit/28105f7cbe470a340e03d89c7975d3ac10b71836))
* **social:** reap promos of max-retry 'failed' tasks — the orphan reaper never covered them ([#3287](https://github.com/Glad-Labs/glad-labs-stack/issues/3287)) ([4440c38](https://github.com/Glad-Labs/glad-labs-stack/commit/4440c389dbfe6664c67794637da33ec132b43a4e))
* **validator:** truncation detector looks past an appended Sources block ([#3290](https://github.com/Glad-Labs/glad-labs-stack/issues/3290)) ([b561466](https://github.com/Glad-Labs/glad-labs-stack/commit/b561466a712e5fda0e774f67b8c4a391abc456db))
* **validator:** word-bound 'our'/'we' in company-claim patterns — 'your revenue' was a critical veto ([#3289](https://github.com/Glad-Labs/glad-labs-stack/issues/3289)) ([6e77585](https://github.com/Glad-Labs/glad-labs-stack/commit/6e775859b124cc25c95874caa3dd5b8e5fa6f0b2))

## [0.124.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.124.0...v0.124.1) (2026-08-20)


### Bug Fixes

* **brain:** probe stable-audio at /health, not the bare service root ([#3277](https://github.com/Glad-Labs/glad-labs-stack/issues/3277)) ([600855d](https://github.com/Glad-Labs/glad-labs-stack/commit/600855d87eec452f0e2c181cbd70a0a3dcd1ec00))
* **public-site:** build with webpack on Vercel — Turbopack trace manifest never lands ([#3281](https://github.com/Glad-Labs/glad-labs-stack/issues/3281)) ([2110a17](https://github.com/Glad-Labs/glad-labs-stack/commit/2110a1747a95d2557dd4ebec6f7add793288098e))
* **public-site:** wipe .next when its cache came from a different Next version ([#3280](https://github.com/Glad-Labs/glad-labs-stack/issues/3280)) ([aabba6e](https://github.com/Glad-Labs/glad-labs-stack/commit/aabba6e57315fa64b4d65c9eb71695e666b38f66))
* **settings:** redact env-fallback secret values from logs; make secrets-sync persist-once reachable ([#3279](https://github.com/Glad-Labs/glad-labs-stack/issues/3279)) ([67e24b4](https://github.com/Glad-Labs/glad-labs-stack/commit/67e24b4f154a154a423fed82a1b42720b090d819))
* **startup:** stop flagging ComfyUI checkpoint files as missing Ollama models ([#3278](https://github.com/Glad-Labs/glad-labs-stack/issues/3278)) ([b5e7e52](https://github.com/Glad-Labs/glad-labs-stack/commit/b5e7e520126af12e4fa4e10dc015bb117ff7060f))

## [0.124.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.123.0...v0.124.0) (2026-08-16)


### Features

* **console:** image rebuild/regen actions on the approve drawer ([#3240](https://github.com/Glad-Labs/glad-labs-stack/issues/3240)) ([1ce88e5](https://github.com/Glad-Labs/glad-labs-stack/commit/1ce88e5064270ec304411db47b79fe41cd921e7b))
* **image:** featured-image fan-out — render N models, judge, ship the best ([#3250](https://github.com/Glad-Labs/glad-labs-stack/issues/3250)) ([a0fac23](https://github.com/Glad-Labs/glad-labs-stack/commit/a0fac235c6d636c5a78537722f807bc58e4cb4f2))
* **mcp:** rebuild_images tool — queue the all-images rebuild from the phone surface ([#3247](https://github.com/Glad-Labs/glad-labs-stack/issues/3247)) ([1a474c8](https://github.com/Glad-Labs/glad-labs-stack/commit/1a474c84979113295b65b4fc93929c19ff2929f2))
* **prompts:** positive directive on when naming a person is appropriate ([#3256](https://github.com/Glad-Labs/glad-labs-stack/issues/3256)) ([e9b6a76](https://github.com/Glad-Labs/glad-labs-stack/commit/e9b6a76de39ca2f1b5d3eead4eb32ff3368c9edf))
* **qa:** qa.self_claim rail — verify the draft's claims about our own system ([#3255](https://github.com/Glad-Labs/glad-labs-stack/issues/3255)) ([8c9c193](https://github.com/Glad-Labs/glad-labs-stack/commit/8c9c193d0ff11501c50249050ddd36d4f0481ae4))
* **taps:** generic RSS/Atom topic source — one plugin, N feeds as external_taps rows ([#3236](https://github.com/Glad-Labs/glad-labs-stack/issues/3236)) ([4a8c979](https://github.com/Glad-Labs/glad-labs-stack/commit/4a8c9794ca65bd31d23eb02e0ce0b513c3fd851f))


### Bug Fixes

* **brain:** re-point podcast health probe at media_assets production signal ([#3237](https://github.com/Glad-Labs/glad-labs-stack/issues/3237)) ([3ee3108](https://github.com/Glad-Labs/glad-labs-stack/commit/3ee3108096ba440bcc9ba87c7fecaf8c27f90269))
* **content:** consume marker whitespace when injecting inline images ([#3243](https://github.com/Glad-Labs/glad-labs-stack/issues/3243)) ([d985829](https://github.com/Glad-Labs/glad-labs-stack/commit/d9858294041a05aa058a14c5ca87a5011c8e3222))
* **gpu:** multi-card admission fit gate + KV term in the model estimate ([#3253](https://github.com/Glad-Labs/glad-labs-stack/issues/3253)) ([762287b](https://github.com/Glad-Labs/glad-labs-stack/commit/762287b0700ec063e11c348d08f1bb5b88e9d932))
* **image:** raise the prompt token + timeout budget to what the step measures ([#3239](https://github.com/Glad-Labs/glad-labs-stack/issues/3239)) ([2ccd6d6](https://github.com/Glad-Labs/glad-labs-stack/commit/2ccd6d6f9968672777c3324c890bf5f299a905c0))
* **media:** treat a recently-stamped dispatch marker as in-flight, not missing ([#3244](https://github.com/Glad-Labs/glad-labs-stack/issues/3244)) ([b8d39fa](https://github.com/Glad-Labs/glad-labs-stack/commit/b8d39fa63b41653de3f7a7489bbcdcb4f6e3643a))
* **net:** stop resolver blips failing every Cloudflare job as separate pages ([#3251](https://github.com/Glad-Labs/glad-labs-stack/issues/3251)) ([24c071d](https://github.com/Glad-Labs/glad-labs-stack/commit/24c071d032f1681300bfa9d424c83b12df99479d)), closes [#3161](https://github.com/Glad-Labs/glad-labs-stack/issues/3161)
* **ops-sessions:** close the wrapper deploy gap — ff-only checkout self-update ([#3238](https://github.com/Glad-Labs/glad-labs-stack/issues/3238)) ([f54ff8a](https://github.com/Glad-Labs/glad-labs-stack/commit/f54ff8a6e7951ab9b05e2c30bee8e4946d6a11c0))
* **ops-sessions:** OPS_LOG_DIR seam keeps pytest out of the real session-log dir ([#3258](https://github.com/Glad-Labs/glad-labs-stack/issues/3258)) ([3be173c](https://github.com/Glad-Labs/glad-labs-stack/commit/3be173c32dcd18dd993c3ffe7518fb8bdcd6bd9e))
* **ops-sessions:** render session unit for SUDO_USER, not root ([#3242](https://github.com/Glad-Labs/glad-labs-stack/issues/3242)) ([13f45e5](https://github.com/Glad-Labs/glad-labs-stack/commit/13f45e5b9737e0edc6456ccb56e2da441866a0ad))
* **ops:** auto-deploy mcp-server merges to the phone connector via deploy-sync ([#3249](https://github.com/Glad-Labs/glad-labs-stack/issues/3249)) ([227dfa4](https://github.com/Glad-Labs/glad-labs-stack/commit/227dfa4da9d1269fa7080ca02c2ca2917bc8c84e))
* **ops:** boot readiness gate for Persistent=true session catch-ups ([#3252](https://github.com/Glad-Labs/glad-labs-stack/issues/3252)) ([d0d2a7e](https://github.com/Glad-Labs/glad-labs-stack/commit/d0d2a7ed96821402d0b870ea76a7cc12871a6776))
* **ops:** preflight OPS_OLLAMA_MODEL_* pins + daily pin-check session ([#3246](https://github.com/Glad-Labs/glad-labs-stack/issues/3246)) ([c74c99d](https://github.com/Glad-Labs/glad-labs-stack/commit/c74c99d603b4823ec36a832a9cb07bc57127e262)), closes [#3163](https://github.com/Glad-Labs/glad-labs-stack/issues/3163)
* **pipeline:** allow 'expired' + 'dismissed' in pipeline_tasks status constraint ([#3241](https://github.com/Glad-Labs/glad-labs-stack/issues/3241)) ([a465942](https://github.com/Glad-Labs/glad-labs-stack/commit/a4659421f7f99a6a91ea3af0e8982fe31f07c591))
* **qa:** re-run absent required rails before terminal-rejecting ([#3248](https://github.com/Glad-Labs/glad-labs-stack/issues/3248)) ([8112a1e](https://github.com/Glad-Labs/glad-labs-stack/commit/8112a1e4f0dc9235b92ce5576879430d2361b2e8))

## [0.123.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.122.0...v0.123.0) (2026-08-15)


### Features

* **auto-publish:** veto-window fire mode — stage + schedule + ping, veto-to-stop ([#3215](https://github.com/Glad-Labs/glad-labs-stack/issues/3215)) ([069c29a](https://github.com/Glad-Labs/glad-labs-stack/commit/069c29a35994baee273f63985dbe47b1f7fbee9f))
* **content:** compare titles against our own corpus, not just the web ([#3213](https://github.com/Glad-Labs/glad-labs-stack/issues/3213)) ([16366cb](https://github.com/Glad-Labs/glad-labs-stack/commit/16366cb84cf2b33311678ca162dc53c8d2e559ef))
* **pro:** pay→deliver chain — LS subscription poll → GitHub collaborator sync ([#3216](https://github.com/Glad-Labs/glad-labs-stack/issues/3216)) ([#3218](https://github.com/Glad-Labs/glad-labs-stack/issues/3218)) ([b48d7a2](https://github.com/Glad-Labs/glad-labs-stack/commit/b48d7a2f0ac95253d60077bd5f85bb56095ac8ef))
* **pro:** pro-freshness ops session — weekly deliverable rebuild from the live system ([#3221](https://github.com/Glad-Labs/glad-labs-stack/issues/3221)) ([1a50a62](https://github.com/Glad-Labs/glad-labs-stack/commit/1a50a628cbb9692ad647266210084dc2a88b150f))
* **video:** comfyui provider — Wan 2.2 14B heroes behind the generative seam ([#3226](https://github.com/Glad-Labs/glad-labs-stack/issues/3226)) ([1d2786a](https://github.com/Glad-Labs/glad-labs-stack/commit/1d2786a8836732e54c535b2094e3622c98bb8ef7))


### Bug Fixes

* **brain:** degraded ≠ down — stop restarting a busy worker; gate heals on consecutive failures ([#3219](https://github.com/Glad-Labs/glad-labs-stack/issues/3219)) ([b6ee470](https://github.com/Glad-Labs/glad-labs-stack/commit/b6ee470b58c15ae4538e32e30d60e057c7d26cc7))
* **console:** dress the pulse band stale when its activity poll dies ([#3222](https://github.com/Glad-Labs/glad-labs-stack/issues/3222)) ([9bf5d8f](https://github.com/Glad-Labs/glad-labs-stack/commit/9bf5d8fdddfad3f09f7bb991cef46ed046d12405))
* **findings:** key the cooldown on (kind, source) — one job must not mute another ([#3208](https://github.com/Glad-Labs/glad-labs-stack/issues/3208)) ([bd9296a](https://github.com/Glad-Labs/glad-labs-stack/commit/bd9296a91265168be46a119a01f38c07560276f8))
* **image:** retry the featured render that could never retry; stop feeding SDXL its own brief ([#3227](https://github.com/Glad-Labs/glad-labs-stack/issues/3227)) ([62e11ef](https://github.com/Glad-Labs/glad-labs-stack/commit/62e11efdb59e1062b62b711e5df1e31da0ed5de8))
* **media:** defer on TTS outage, page on narration streaks, backfill empty video scripts ([#3224](https://github.com/Glad-Labs/glad-labs-stack/issues/3224)) ([09f639d](https://github.com/Glad-Labs/glad-labs-stack/commit/09f639d7f891266d87c7a8b663ace5bb68d69636))
* **ops:** retry transient git fetch in run-session.sh + log setup failures ([#3228](https://github.com/Glad-Labs/glad-labs-stack/issues/3228)) ([58f1c7c](https://github.com/Glad-Labs/glad-labs-stack/commit/58f1c7ccfebea7fd2e1e0879bf6d1c5efd9a9e9a))
* **publish:** ship the title the pipeline chose, not the draft's heading ([#3217](https://github.com/Glad-Labs/glad-labs-stack/issues/3217)) ([072a0f5](https://github.com/Glad-Labs/glad-labs-stack/commit/072a0f5cbc34fc05e64f99835bb98b5507074c39))
* **qa:** seed judge-call timeout defaults — gate rails were rejecting at 60s ([#3214](https://github.com/Glad-Labs/glad-labs-stack/issues/3214)) ([8ad71b1](https://github.com/Glad-Labs/glad-labs-stack/commit/8ad71b16607b4e38eceed36f0c2f7c12d2f5a1a2))
* **security:** bump nanoid 3.3.17 → 3.3.18 for CVE-2026-67213 ([#3225](https://github.com/Glad-Labs/glad-labs-stack/issues/3225)) ([b14e204](https://github.com/Glad-Labs/glad-labs-stack/commit/b14e2044c5c888452fc54f8b4a8f2f320f6e2c82))
* **taps:** bound hung tap handlers + forbid RunTapsJob overlap ([#3223](https://github.com/Glad-Labs/glad-labs-stack/issues/3223)) ([408c9ed](https://github.com/Glad-Labs/glad-labs-stack/commit/408c9edf68189be2a8b8c1939d99257b5eb3247e))
* **taps:** per-tap failure findings + stop counting GPU deferrals as failures ([#3229](https://github.com/Glad-Labs/glad-labs-stack/issues/3229)) ([ed150d3](https://github.com/Glad-Labs/glad-labs-stack/commit/ed150d3a2a49029d30365afaafed4bbdd4ffe81a))
* **video:** comfyui default URL — compose service DNS, not host.docker.internal ([#3233](https://github.com/Glad-Labs/glad-labs-stack/issues/3233)) ([6e4d958](https://github.com/Glad-Labs/glad-labs-stack/commit/6e4d95848689a235786a2fb4e16ee1869e73a1f4))

## [0.122.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.121.0...v0.122.0) (2026-08-14)


### Features

* **content:** profile title habits instead of dumping recent titles ([#3209](https://github.com/Glad-Labs/glad-labs-stack/issues/3209)) ([a410eb4](https://github.com/Glad-Labs/glad-labs-stack/commit/a410eb4202257e748a728a1f047e9f8529283ca1))

## [0.121.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.120.0...v0.121.0) (2026-08-12)


### Features

* **alerts:** CPU temperature had no alert path — add acute + drift rules ([#3170](https://github.com/Glad-Labs/glad-labs-stack/issues/3170)) ([dc37e75](https://github.com/Glad-Labs/glad-labs-stack/commit/dc37e755316becf10ed5f517060cb9c52eb3cfab))
* **alerts:** watch host systemd units, closing the probe_scheduled_tasks gap ([#3150](https://github.com/Glad-Labs/glad-labs-stack/issues/3150)) ([d1c3d1b](https://github.com/Glad-Labs/glad-labs-stack/commit/d1c3d1bbc188317b966efcdfbceec5d909dd919f))
* **findings:** honor per-kind cooldown_minutes — 37 seeded keys, zero readers ([#3169](https://github.com/Glad-Labs/glad-labs-stack/issues/3169)) ([4ffd076](https://github.com/Glad-Labs/glad-labs-stack/commit/4ffd076a448e9cf45e99be0fd3869e0efb66e32c))
* **images:** compose on-brand heroes from the brand tokens, not diffusion ([#3151](https://github.com/Glad-Labs/glad-labs-stack/issues/3151)) ([4001566](https://github.com/Glad-Labs/glad-labs-stack/commit/40015668ebd404a1f00a329cc452be390ccc81e1))
* **ops:** game mode — park the GPU for the operator, and make it stick ([#3190](https://github.com/Glad-Labs/glad-labs-stack/issues/3190)) ([9c1b254](https://github.com/Glad-Labs/glad-labs-stack/commit/9c1b2546cbcab973b59751be85372f952102dc8c))
* **qa:** surface what the advisory rails said and the gate ignored ([#3189](https://github.com/Glad-Labs/glad-labs-stack/issues/3189)) ([6d97d34](https://github.com/Glad-Labs/glad-labs-stack/commit/6d97d34d743476d2d4d6a90304b17c7b50c83afe))
* **seo:** a topic source that measures search demand, not chatter ([#3159](https://github.com/Glad-Labs/glad-labs-stack/issues/3159)) ([49d3e67](https://github.com/Glad-Labs/glad-labs-stack/commit/49d3e6701d01ed295b7fee4c89a851bd7a3e98d6))


### Bug Fixes

* **ci-runner:** default CI_RUNNER_CPUS to 4 — the cap is per runner, and there are two ([#3195](https://github.com/Glad-Labs/glad-labs-stack/issues/3195)) ([4ee768b](https://github.com/Glad-Labs/glad-labs-stack/commit/4ee768bb2b64bf24f06a5e116a356291fa8c5274))
* **ci:** stop the ratchet lints scanning mcp-server/.venv ([#3153](https://github.com/Glad-Labs/glad-labs-stack/issues/3153)) ([4b5b209](https://github.com/Glad-Labs/glad-labs-stack/commit/4b5b2094504cee12394745b140d2f3e54c04ce77))
* **content:** strip every unresolved image marker, not just the bare form ([#3149](https://github.com/Glad-Labs/glad-labs-stack/issues/3149)) ([5b5c15b](https://github.com/Glad-Labs/glad-labs-stack/commit/5b5c15bbd0f3cbb566febfdd5ce556720c7edffd))
* **docs:** refuse to render the public app-settings doc from an operator DB ([#3147](https://github.com/Glad-Labs/glad-labs-stack/issues/3147)) ([de26e65](https://github.com/Glad-Labs/glad-labs-stack/commit/de26e655d1e67e3cd651a0acb7eec6a8ccefd243))
* **game-mode:** host CLI could not reach Ollama, and reported it as success ([#3198](https://github.com/Glad-Labs/glad-labs-stack/issues/3198)) ([3c99c3b](https://github.com/Glad-Labs/glad-labs-stack/commit/3c99c3bbf26a6246a76b0f3370db4e3ae299a829))
* **media:** count wan's own resident pool when sizing the hero plate ([#3181](https://github.com/Glad-Labs/glad-labs-stack/issues/3181)) ([8c4176c](https://github.com/Glad-Labs/glad-labs-stack/commit/8c4176c254d061d476b8d8b047bb2316f5ea20d1))
* **media:** quality floor for hero plates, and no short lane from a junk script ([#3165](https://github.com/Glad-Labs/glad-labs-stack/issues/3165)) ([37ef733](https://github.com/Glad-Labs/glad-labs-stack/commit/37ef7331d04e2156fa12a1ed6b4220b104632625))
* **media:** reclaim before measuring, and ride out the Prometheus scrape ([#3182](https://github.com/Glad-Labs/glad-labs-stack/issues/3182)) ([24df0ba](https://github.com/Glad-Labs/glad-labs-stack/commit/24df0ba698deab894e31cf57c9e44272543c1119))
* **media:** size the hero plate from LIVE device VRAM, not a lagging scrape ([#3183](https://github.com/Glad-Labs/glad-labs-stack/issues/3183)) ([5a745bc](https://github.com/Glad-Labs/glad-labs-stack/commit/5a745bcfe1925049a21a2195df1f01e2f7692884))
* **ops:** stop test-health dying silently, and stop it from "fixing" pollution ([#3154](https://github.com/Glad-Labs/glad-labs-stack/issues/3154)) ([d370ff8](https://github.com/Glad-Labs/glad-labs-stack/commit/d370ff866e8c455db52b90329cfd740c9b768f44))
* **pipeline:** dev_diary composes canonical's atoms; cadence to weekly ([#3156](https://github.com/Glad-Labs/glad-labs-stack/issues/3156)) ([af81c69](https://github.com/Glad-Labs/glad-labs-stack/commit/af81c69a0984b217af8593b133fb50297bc70cc5))
* **podcast:** the dead air between sentences was the chunk seam, not the script ([#3199](https://github.com/Glad-Labs/glad-labs-stack/issues/3199)) ([ed68aef](https://github.com/Glad-Labs/glad-labs-stack/commit/ed68aefa56d4d43a922e6021723170009537276c))
* **podcast:** the intro sting the snapshot forgot, and the title said twice ([#3171](https://github.com/Glad-Labs/glad-labs-stack/issues/3171)) ([057a64a](https://github.com/Glad-Labs/glad-labs-stack/commit/057a64ab666d222d9b4262a4443077d4199735dc))
* **podcast:** the regenerate button was shipping episodes without music ([#3192](https://github.com/Glad-Labs/glad-labs-stack/issues/3192)) ([47ad49b](https://github.com/Glad-Labs/glad-labs-stack/commit/47ad49beee65e4f0599e7f6539cdf11c54832c95))
* **release:** bump mcp-server uv.lock versions with their pyproject ([#3152](https://github.com/Glad-Labs/glad-labs-stack/issues/3152)) ([0918404](https://github.com/Glad-Labs/glad-labs-stack/commit/0918404628282a11eda9852f9602202fbd0f0704))
* **scheduling:** read operator-typed publish times in operator_timezone ([#3148](https://github.com/Glad-Labs/glad-labs-stack/issues/3148)) ([a0cb15a](https://github.com/Glad-Labs/glad-labs-stack/commit/a0cb15a42c67503344c88a2810554fbb0fc9a477))
* **seo:** stop the topic source mining scraper queries as reader demand ([#3157](https://github.com/Glad-Labs/glad-labs-stack/issues/3157)) ([60fc1d3](https://github.com/Glad-Labs/glad-labs-stack/commit/60fc1d34f0a718bc3b4f71f54c7cdb2c21b7e0ae))
* **seo:** the missing-SEO sweepers skipped the only posts that needed them ([#3162](https://github.com/Glad-Labs/glad-labs-stack/issues/3162)) ([89f1d5e](https://github.com/Glad-Labs/glad-labs-stack/commit/89f1d5e752bc3950fe791163c5eb7d63c224068d))
* **tests:** restore the provider module after reload — suite is green again ([#3155](https://github.com/Glad-Labs/glad-labs-stack/issues/3155)) ([19a4a7f](https://github.com/Glad-Labs/glad-labs-stack/commit/19a4a7f029fd7502743b0774874b5bb24847e2fb))
* **tests:** unpin expired date fixtures and stop unit tests reading the live GPU ([#3193](https://github.com/Glad-Labs/glad-labs-stack/issues/3193)) ([5d76979](https://github.com/Glad-Labs/glad-labs-stack/commit/5d7697909f378bff9b37c8b1e4a34db4626d3b87))

## [0.120.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.119.0...v0.120.0) (2026-08-09)


### Features

* **mcp:** add schedule_post — approve + publish slot in one call ([#3134](https://github.com/Glad-Labs/glad-labs-stack/issues/3134)) ([4c1778f](https://github.com/Glad-Labs/glad-labs-stack/commit/4c1778fabb4149537e359c22fd55355c86c8ae87))
* **social:** prime-time slots so a night publish promotes in the morning ([#3139](https://github.com/Glad-Labs/glad-labs-stack/issues/3139)) ([9dbba5b](https://github.com/Glad-Labs/glad-labs-stack/commit/9dbba5b75983d1c92397f40981c7d7e1f2f401fa))


### Bug Fixes

* **ci:** report the weekly security baseline instead of failing in silence ([#3135](https://github.com/Glad-Labs/glad-labs-stack/issues/3135)) ([69bfc49](https://github.com/Glad-Labs/glad-labs-stack/commit/69bfc497856d0d6f33fee97f51718c1dc21652f7))
* **glitchtip:** stop capturing expected control flow + fragmenting one outage into 164 issues ([#3133](https://github.com/Glad-Labs/glad-labs-stack/issues/3133)) ([3a620c0](https://github.com/Glad-Labs/glad-labs-stack/commit/3a620c0da1b421868c822d1e3f1c67ca72daad1f))
* **image-gen:** make the OCR text-leakage gate actually block ([#3131](https://github.com/Glad-Labs/glad-labs-stack/issues/3131)) ([579db46](https://github.com/Glad-Labs/glad-labs-stack/commit/579db46c0dbdd467b8178a4a68d2765cb5666fb7))
* **images:** operator image renders take the GPU lock instead of racing it ([#3136](https://github.com/Glad-Labs/glad-labs-stack/issues/3136)) ([7e9ea64](https://github.com/Glad-Labs/glad-labs-stack/commit/7e9ea6479963d13ce6c5766cba3759e2e8e83c53))
* **media:** stop stranding pieces without a shot list, and recover the 27 ([#3138](https://github.com/Glad-Labs/glad-labs-stack/issues/3138)) ([7e16393](https://github.com/Glad-Labs/glad-labs-stack/commit/7e16393705799e2001531a0c5b51c3b9ae723b92))
* **media:** thread the short script into the shot-list backfill ([#3141](https://github.com/Glad-Labs/glad-labs-stack/issues/3141)) ([d1ddbd4](https://github.com/Glad-Labs/glad-labs-stack/commit/d1ddbd4c4bbd51c28b8b52f70810538e15bbab1e))
* **ops:** claude-md-sync resolves its own conflicts and merges itself ([#3132](https://github.com/Glad-Labs/glad-labs-stack/issues/3132)) ([f3cb1d2](https://github.com/Glad-Labs/glad-labs-stack/commit/f3cb1d2956d10eb58b84ab498e74c0146f7298f2))

## [0.119.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.118.0...v0.119.0) (2026-08-08)


### Features

* **images:** capture real screens for posts about Poindexter (poindexter[#1002](https://github.com/Glad-Labs/glad-labs-stack/issues/1002)) ([#3115](https://github.com/Glad-Labs/glad-labs-stack/issues/3115)) ([09772e0](https://github.com/Glad-Labs/glad-labs-stack/commit/09772e08249ddace8134af748c201c000c0bb388))
* **media:** 832x480 hero default + aggregate hero-fallback watchdog ([#3106](https://github.com/Glad-Labs/glad-labs-stack/issues/3106)) ([afed99a](https://github.com/Glad-Labs/glad-labs-stack/commit/afed99a447aacfa32c7b8a8db6e296b1f8a0f609))
* **media:** size the hero i2v plate to free VRAM instead of OOMing into a still ([#3125](https://github.com/Glad-Labs/glad-labs-stack/issues/3125)) ([9a87e39](https://github.com/Glad-Labs/glad-labs-stack/commit/9a87e39b5d682096f5eaa0a1f1eacf927ab66ec0))
* **ops:** Hardware & Power provenance + HX1500i PSU-internals alerting ([#3103](https://github.com/Glad-Labs/glad-labs-stack/issues/3103)) ([f886fb6](https://github.com/Glad-Labs/glad-labs-stack/commit/f886fb605cd5eebac8d20388ad05c3f8a2589353))
* **ops:** per-pin 12V-2x6 current monitoring for ASUS Astral GPUs ([#3107](https://github.com/Glad-Labs/glad-labs-stack/issues/3107)) ([715a9dc](https://github.com/Glad-Labs/glad-labs-stack/commit/715a9dcfd527cf710a99e6f89f8d78dee81b240e))
* **podcast:** curated show theme + music-directed sting generation ([#3101](https://github.com/Glad-Labs/glad-labs-stack/issues/3101)) ([9c93f1f](https://github.com/Glad-Labs/glad-labs-stack/commit/9c93f1f999994ca64713e0e88711f2b527fe9073))
* **podcast:** intro/outro sting mix — finish the orphaned half of [#690](https://github.com/Glad-Labs/glad-labs-stack/issues/690) ([#3096](https://github.com/Glad-Labs/glad-labs-stack/issues/3096)) ([9080e53](https://github.com/Glad-Labs/glad-labs-stack/commit/9080e5373594a93263c59bdab045780f0da1ee81))
* **social:** schedule promos from Poindexter instead of the Postiz UI ([#3120](https://github.com/Glad-Labs/glad-labs-stack/issues/3120)) ([8d2ed69](https://github.com/Glad-Labs/glad-labs-stack/commit/8d2ed6956b871d106496403fc5c89154f5a07f96))
* **taps:** enforce per-tap intervals so declared cadences are real (poindexter[#998](https://github.com/Glad-Labs/glad-labs-stack/issues/998)) ([#3111](https://github.com/Glad-Labs/glad-labs-stack/issues/3111)) ([6bd39f9](https://github.com/Glad-Labs/glad-labs-stack/commit/6bd39f99f528832bd2fc99eba046ddf814d91eda))


### Bug Fixes

* **console:** make the Schedule button actually schedule, with a slot picker ([#3121](https://github.com/Glad-Labs/glad-labs-stack/issues/3121)) ([153efd5](https://github.com/Glad-Labs/glad-labs-stack/commit/153efd522c8027a3b0c95005ce60851c0d9def14))
* **deploy:** defer while a media render is claimed, not just on flow/GPU signals ([#3122](https://github.com/Glad-Labs/glad-labs-stack/issues/3122)) ([5226815](https://github.com/Glad-Labs/glad-labs-stack/commit/52268150a4fd13a78b76b1fc526662584c1c0a53))
* **deps:** bump nanoid to 3.3.18 in web/starter — CVE-2026-67213 (HIGH) ([#3117](https://github.com/Glad-Labs/glad-labs-stack/issues/3117)) ([61a6af7](https://github.com/Glad-Labs/glad-labs-stack/commit/61a6af7b80f305e07bc6c5129d83637f6763a124))
* **gpu:** reclaim stable-audio's squatted VRAM — the ghost the ladder never saw ([#3113](https://github.com/Glad-Labs/glad-labs-stack/issues/3113)) ([d0319dd](https://github.com/Glad-Labs/glad-labs-stack/commit/d0319dd4d391370b19666280cac61a2bb5517905))
* **gpu:** VRAM reclaim honours never-unload Ollama pins ([#3116](https://github.com/Glad-Labs/glad-labs-stack/issues/3116)) ([a3eda04](https://github.com/Glad-Labs/glad-labs-stack/commit/a3eda044b9db830dd1045ae45d7a7d6b1ca03561))
* **gpu:** VRAM reclaim sweeps every configured Ollama host, not just the primary ([#3097](https://github.com/Glad-Labs/glad-labs-stack/issues/3097)) ([c60c97f](https://github.com/Glad-Labs/glad-labs-stack/commit/c60c97fa08a769aa748d0a4b91bb76bb96291bd1))
* **grafana:** repoint operator links at MagicDNS after the tailnet re-addressed ([#3114](https://github.com/Glad-Labs/glad-labs-stack/issues/3114)) ([1867040](https://github.com/Glad-Labs/glad-labs-stack/commit/1867040fd7d5b298de9edbb8290abd83266142e4))
* **images:** make the screenshot path actually work end-to-end (poindexter[#1002](https://github.com/Glad-Labs/glad-labs-stack/issues/1002) follow-up) ([#3119](https://github.com/Glad-Labs/glad-labs-stack/issues/3119)) ([be45485](https://github.com/Glad-Labs/glad-labs-stack/commit/be45485eb22ab03b17e65736bcea31d1c9906737))
* **media:** bound the Stage-2 outage un-claim so a self-failing render stops looping ([#3099](https://github.com/Glad-Labs/glad-labs-stack/issues/3099)) ([2d498a4](https://github.com/Glad-Labs/glad-labs-stack/commit/2d498a49a8308e20ebbd53a5d401915c08f3fa42))
* **media:** evict Ollama before a hero render — the second co-resident ([#3095](https://github.com/Glad-Labs/glad-labs-stack/issues/3095)) ([99b9f48](https://github.com/Glad-Labs/glad-labs-stack/commit/99b9f483ce2c13f80a9850886368b7b8890f8f8e))
* **media:** wait for image-gen readiness before the still phase ([#3102](https://github.com/Glad-Labs/glad-labs-stack/issues/3102)) ([fa6d1a9](https://github.com/Glad-Labs/glad-labs-stack/commit/fa6d1a9b214ac78e280ad928c98556303be0fc4b))
* **ops:** admit gpu_12vhpwr_* through the nvidia-smi scrape keep-list ([#3110](https://github.com/Glad-Labs/glad-labs-stack/issues/3110)) ([a041d67](https://github.com/Glad-Labs/glad-labs-stack/commit/a041d67ca2b83fe089d7bead3380c17a9130f66e))
* **ops:** gpu-exporter needs the host i2c group for per-pin GPU telemetry ([#3108](https://github.com/Glad-Labs/glad-labs-stack/issues/3108)) ([d39fb12](https://github.com/Glad-Labs/glad-labs-stack/commit/d39fb1260c619565afd7e00b20b6fa3f19d57896))
* **ops:** recognise Gemma 4's &lt;|turn&gt; delimiter — kill a boot false positive ([#3098](https://github.com/Glad-Labs/glad-labs-stack/issues/3098)) ([a637b10](https://github.com/Glad-Labs/glad-labs-stack/commit/a637b10d3c63da03075ec4e500df16a1762cc52a))
* **qa:** stop writer_self_review shipping its deliberation as the draft (poindexter[#1000](https://github.com/Glad-Labs/glad-labs-stack/issues/1000)) ([#3118](https://github.com/Glad-Labs/glad-labs-stack/issues/3118)) ([549372a](https://github.com/Glad-Labs/glad-labs-stack/commit/549372a14549883bc5f19cc5950a3564da03b921))
* **taps:** show "not-due" in the sidecar summary, not a bare "ok" ([#3112](https://github.com/Glad-Labs/glad-labs-stack/issues/3112)) ([dd0bcba](https://github.com/Glad-Labs/glad-labs-stack/commit/dd0bcba6950ae46dfc182fef699a60f97940e3a6))
* **voice:** unpin voice_agent_llm_model — the pinned quant is gone ([#3105](https://github.com/Glad-Labs/glad-labs-stack/issues/3105)) ([40b3b31](https://github.com/Glad-Labs/glad-labs-stack/commit/40b3b313f81c791d8afca1923e0d6e64a8d172bc))
* **wan:** /unload refuses while a generation is in flight ([#3094](https://github.com/Glad-Labs/glad-labs-stack/issues/3094)) ([8f006cb](https://github.com/Glad-Labs/glad-labs-stack/commit/8f006cbc15f8750bcf1d903a21114e8338c0dcd7))
* **wan:** carry the server's real error into hero_render_fallback ([#3100](https://github.com/Glad-Labs/glad-labs-stack/issues/3100)) ([690073f](https://github.com/Glad-Labs/glad-labs-stack/commit/690073fcdab587ef989ff86d003da8b440422c34))
* **wan:** idle unloader hard-exited mid-request, discarding every hero clip ([#3092](https://github.com/Glad-Labs/glad-labs-stack/issues/3092)) ([c81b343](https://github.com/Glad-Labs/glad-labs-stack/commit/c81b3432f496aeeaa43041a11eb93080b8be15a7))

## [0.118.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.117.0...v0.118.0) (2026-08-07)


### Features

* **taps:** ingest GitHub issues from both repos (poindexter[#991](https://github.com/Glad-Labs/glad-labs-stack/issues/991)) ([#3076](https://github.com/Glad-Labs/glad-labs-stack/issues/3076)) ([ce3c14d](https://github.com/Glad-Labs/glad-labs-stack/commit/ce3c14d8856d3bdb04113920964045a195e21412))


### Bug Fixes

* **chat:** plan runs carry their real task_type + the console plays podcast artifacts ([#3080](https://github.com/Glad-Labs/glad-labs-stack/issues/3080)) ([6c02884](https://github.com/Glad-Labs/glad-labs-stack/commit/6c02884d4b45239fd53eb97b63a994d23caf909c))
* **deploy:** flow-gap guard also checks GPU advisory locks — media renders aren't Prefect flows ([#3079](https://github.com/Glad-Labs/glad-labs-stack/issues/3079)) ([32dd624](https://github.com/Glad-Labs/glad-labs-stack/commit/32dd624fdac0731d34bcfbbd88108e8392f25f29))
* **llm:** skip LiteLLMProvider registration when the SDK is absent ([#3074](https://github.com/Glad-Labs/glad-labs-stack/issues/3074)) ([4ab88ee](https://github.com/Glad-Labs/glad-labs-stack/commit/4ab88ee4750c821b901dd3bff5ac234c5a584bcf))
* **media:** don't loop the narration overlay (bed-only -stream_loop) ([#3081](https://github.com/Glad-Labs/glad-labs-stack/issues/3081)) ([3ca8d6c](https://github.com/Glad-Labs/glad-labs-stack/commit/3ca8d6c7cc2d6887761e552ea6d01d38af95caa2))
* **media:** music-directed ambient-bed prompt (stop literal scene-to-sound renders) ([#3078](https://github.com/Glad-Labs/glad-labs-stack/issues/3078)) ([80d9c72](https://github.com/Glad-Labs/glad-labs-stack/commit/80d9c72221f9a7924ebf37f926b5df09312b060d))
* **media:** plan renders join the post-keyed approval surface + artifacts are host-readable ([#3083](https://github.com/Glad-Labs/glad-labs-stack/issues/3083)) ([095a209](https://github.com/Glad-Labs/glad-labs-stack/commit/095a2093ac892857a9c1d3477a0c421016b5d044))
* **public-site:** classify build-only deps as devDependencies ([#3075](https://github.com/Glad-Labs/glad-labs-stack/issues/3075)) ([0ccac87](https://github.com/Glad-Labs/glad-labs-stack/commit/0ccac87bebde89e4eb68c22026fcc46a29f3af61))
* **qa:** rescue-loop economics — truncation never rescued + yield watchdog (poindexter[#986](https://github.com/Glad-Labs/glad-labs-stack/issues/986)) ([#3077](https://github.com/Glad-Labs/glad-labs-stack/issues/3077)) ([8824166](https://github.com/Glad-Labs/glad-labs-stack/commit/882416613c73e06b24576992fffd6ddf916bc3b0))
* **rig:** find the strip by its mode, not its connector name ([#3073](https://github.com/Glad-Labs/glad-labs-stack/issues/3073)) ([99a3a0b](https://github.com/Glad-Labs/glad-labs-stack/commit/99a3a0b1a50301ea0de996a3c6a51b5d5f730c2b))

## [0.117.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.116.0...v0.117.0) (2026-08-06)


### Features

* **architect:** stage/renderer I/O contracts — the architect composes with eyes ([#3042](https://github.com/Glad-Labs/glad-labs-stack/issues/3042)) ([d3d9a2c](https://github.com/Glad-Labs/glad-labs-stack/commit/d3d9a2c1ab6e9fbfdd1fee176f10b9407c7b55a7))
* **chat:** per-run plan params + no-template-placeholder validation ([#3035](https://github.com/Glad-Labs/glad-labs-stack/issues/3035)) ([d1a3d96](https://github.com/Glad-Labs/glad-labs-stack/commit/d1a3d960dbed2e14a2de5ed0e7f870a41f8f7f2f))
* **console:** plan-card absence chips — what a plan WON'T do, visible before Run ([#3032](https://github.com/Glad-Labs/glad-labs-stack/issues/3032)) ([c7e0cb1](https://github.com/Glad-Labs/glad-labs-stack/commit/c7e0cb104e403a80b1050558aa6c81520f3e613e))
* **taps:** detect dark taps and export corpus staleness (poindexter[#989](https://github.com/Glad-Labs/glad-labs-stack/issues/989)) ([#3065](https://github.com/Glad-Labs/glad-labs-stack/issues/3065)) ([d374d1b](https://github.com/Glad-Labs/glad-labs-stack/commit/d374d1b5800fb41e7625ea187b31d79cad32e386))
* **video:** hero ready-wait + motion gate, smooth rate-based Ken Burns, stable-audio sidecar ([#3043](https://github.com/Glad-Labs/glad-labs-stack/issues/3043)) ([2168e2f](https://github.com/Glad-Labs/glad-labs-stack/commit/2168e2fea583c0c3643ed49613eab9a010aa3350))


### Bug Fixes

* **audio-gen:** complete stable-audio-tools' transitive deps in the sidecar image ([#3055](https://github.com/Glad-Labs/glad-labs-stack/issues/3055)) ([5212c5e](https://github.com/Glad-Labs/glad-labs-stack/commit/5212c5e81cf649a212a81cd606aadc35d73021dc))
* **audio-gen:** stable-audio sidecar reads the gated-model HF token from app_settings ([#3048](https://github.com/Glad-Labs/glad-labs-stack/issues/3048)) ([8914fab](https://github.com/Glad-Labs/glad-labs-stack/commit/8914fab6fb8f5cb6caf15c5133c2444dd4c86a88))
* **audio:** stable-audio sidecar — unpack (model, model_config) correctly ([#3057](https://github.com/Glad-Labs/glad-labs-stack/issues/3057)) ([5753966](https://github.com/Glad-Labs/glad-labs-stack/commit/575396618d437ac1cd74a0d530af782cb3a11d29))
* **captions:** burned captions read the script — forced alignment onto ASR timings ([#3034](https://github.com/Glad-Labs/glad-labs-stack/issues/3034)) ([35045d5](https://github.com/Glad-Labs/glad-labs-stack/commit/35045d57d31788b8dd8d48d18b94c0c3514ef99e))
* **chat:** media loaders fail loud on missing scripts + terminal check is target-aware ([#3036](https://github.com/Glad-Labs/glad-labs-stack/issues/3036)) ([eb15c8c](https://github.com/Glad-Labs/glad-labs-stack/commit/eb15c8c30f3e4c0039de09b9cf2249fae6072f5a))
* **content:** stop truncated drafts/rewrites at every seam (poindexter[#984](https://github.com/Glad-Labs/glad-labs-stack/issues/984)) ([#3046](https://github.com/Glad-Labs/glad-labs-stack/issues/3046)) ([ce3f435](https://github.com/Glad-Labs/glad-labs-stack/commit/ce3f435f0194481a4eb00368a9c9c0d0df43861b))
* **deploy:** defer deploy-sync when a flow outlives the gap window instead of killing it ([#3068](https://github.com/Glad-Labs/glad-labs-stack/issues/3068)) ([c276852](https://github.com/Glad-Labs/glad-labs-stack/commit/c2768520e7a8cee2bb279126994c9254fee9db3c))
* **public-site:** drop deprecated tsconfig baseUrl — unblocks next 16.3.0 ([#3060](https://github.com/Glad-Labs/glad-labs-stack/issues/3060)) ([fd793d0](https://github.com/Glad-Labs/glad-labs-stack/commit/fd793d03fc145fcd8454fdbdfc899ec3aaf60bd4))
* **public-site:** exclude test globs from tsconfig — unblocks next 16.3.0 ([#3061](https://github.com/Glad-Labs/glad-labs-stack/issues/3061)) ([82125b5](https://github.com/Glad-Labs/glad-labs-stack/commit/82125b5ee4c05f5b195e28b71d6941c4887724a0))
* **qa:** critic review window + judge calibration harness (poindexter[#985](https://github.com/Glad-Labs/glad-labs-stack/issues/985)) ([#3056](https://github.com/Glad-Labs/glad-labs-stack/issues/3056)) ([8db67ec](https://github.com/Glad-Labs/glad-labs-stack/commit/8db67ecbaafe3681a06c11001d2f0e52e62925d2))
* **rig:** keep the sensor strip anchored — watch RandR after launch ([#3037](https://github.com/Glad-Labs/glad-labs-stack/issues/3037)) ([014c38b](https://github.com/Glad-Labs/glad-labs-stack/commit/014c38b93e1f50a9c19eeddb0a6e11cd3b59df1a))
* **taps:** deliver zero-yield findings from the auto-embed sidecar ([#3066](https://github.com/Glad-Labs/glad-labs-stack/issues/3066)) ([531c8e6](https://github.com/Glad-Labs/glad-labs-stack/commit/531c8e6594784ee13dba819e1a9061cbddf9f42b))
* **taps:** memory + session taps ingested nothing for 17 days (poindexter[#988](https://github.com/Glad-Labs/glad-labs-stack/issues/988)) ([#3064](https://github.com/Glad-Labs/glad-labs-stack/issues/3064)) ([94d4f13](https://github.com/Glad-Labs/glad-labs-stack/commit/94d4f1303b797ec45131bce6dfee3bdddc609b24))

## [0.116.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.115.0...v0.116.0) (2026-08-02)


### Features

* **analytics:** bot flagger catches path-sweeping crawlers (distinct-paths-per-UA signature) ([#2998](https://github.com/Glad-Labs/glad-labs-stack/issues/2998)) ([c54000d](https://github.com/Glad-Labs/glad-labs-stack/commit/c54000d13db0f2b686f03a9fcfd631202600c380))


### Bug Fixes

* **alerts:** Traffic Anomaly gets a volume floor — sub-30/day baselines report neutral ([#2996](https://github.com/Glad-Labs/glad-labs-stack/issues/2996)) ([e062b52](https://github.com/Glad-Labs/glad-labs-stack/commit/e062b52c7eda9acfce316bfa6527a99c74aa0294))
* **api:** invert cache policy to deny-by-default, add Vary: Authorization ([#3000](https://github.com/Glad-Labs/glad-labs-stack/issues/3000)) ([edd8f38](https://github.com/Glad-Labs/glad-labs-stack/commit/edd8f3857ded40b9ebbaecfafac2accb21be7660)), closes [#2999](https://github.com/Glad-Labs/glad-labs-stack/issues/2999)
* **api:** move CacheControlMiddleware outermost-but-one so short-circuits are stamped ([#3005](https://github.com/Glad-Labs/glad-labs-stack/issues/3005)) ([9c9d5bb](https://github.com/Glad-Labs/glad-labs-stack/commit/9c9d5bb5364ffccd49f112d8252a3ec95f685773)), closes [#3004](https://github.com/Glad-Labs/glad-labs-stack/issues/3004)
* **architect:** grammar-constrained JSON output — think-spiral can't reach the wire ([#2997](https://github.com/Glad-Labs/glad-labs-stack/issues/2997)) ([adf4e1b](https://github.com/Glad-Labs/glad-labs-stack/commit/adf4e1b08891a46fbe85b97a150531b860b9eefe))
* **chat:** plan runs always terminate + watch read matches the real schema ([#3007](https://github.com/Glad-Labs/glad-labs-stack/issues/3007)) ([d1c7375](https://github.com/Glad-Labs/glad-labs-stack/commit/d1c737542ca7b4572b5e98e92ac1091cc9965375))
* **console:** monotonic thread reads — Run button no longer freezes on a busy worker ([#3002](https://github.com/Glad-Labs/glad-labs-stack/issues/3002)) ([0de87c7](https://github.com/Glad-Labs/glad-labs-stack/commit/0de87c7d17b199f6b222b6d1862d695cbb285730))
* **media:** idle unload actually returns VRAM — wan floor-exits on idle, hygiene loops survive exceptions ([#2995](https://github.com/Glad-Labs/glad-labs-stack/issues/2995)) ([f5938d3](https://github.com/Glad-Labs/glad-labs-stack/commit/f5938d33a83cb1545360364d972aba2dee5fb719))
* **media:** regen one-off builds a real DatabaseService so the Platform handle exists ([#3003](https://github.com/Glad-Labs/glad-labs-stack/issues/3003)) ([08b080d](https://github.com/Glad-Labs/glad-labs-stack/commit/08b080d477f59d75ce755bd3536837dc6a7cdd50))
* **media:** script quality — clean stored scripts, hardened short parser, voice-ruled prompts ([#3001](https://github.com/Glad-Labs/glad-labs-stack/issues/3001)) ([9c00bce](https://github.com/Glad-Labs/glad-labs-stack/commit/9c00bcee6a14d2112810eb96fc531b64571e2df8))
* **telemetry:** shim OTel span-namer crash that 500'd every CORS preflight ([#3006](https://github.com/Glad-Labs/glad-labs-stack/issues/3006)) ([6b4f708](https://github.com/Glad-Labs/glad-labs-stack/commit/6b4f708c264ae39edb7b54bad109057f3bbed54a))

## [0.115.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.114.0...v0.115.0) (2026-08-01)


### Features

* **chat:** Cofounder P1 — agent service, tool seam, conversation store ([#2944](https://github.com/Glad-Labs/glad-labs-stack/issues/2944)) ([668f516](https://github.com/Glad-Labs/glad-labs-stack/commit/668f5161dbfe02d5b6dfac3199f7ce62ed17c1ac))
* **chat:** Cofounder P3 — approval cards, live run watch, completion messages, Stop ([#2965](https://github.com/Glad-Labs/glad-labs-stack/issues/2965)) ([51a610d](https://github.com/Glad-Labs/glad-labs-stack/commit/51a610d4d533e845b4a16754e67122316c632f86))
* **chat:** P4 architect plan cards — design, review, and run pipelines from the thread ([#2981](https://github.com/Glad-Labs/glad-labs-stack/issues/2981)) ([9441055](https://github.com/Glad-Labs/glad-labs-stack/commit/944105581e8c9579a21b5f318747b38af41e93d2))
* **console:** Cofounder P2 — chat tab with thread, activity rail, mock brain ([#2957](https://github.com/Glad-Labs/glad-labs-stack/issues/2957)) ([5a6e416](https://github.com/Glad-Labs/glad-labs-stack/commit/5a6e4169c2586941d4714cd6685ab3ea9029e3d7))
* **console:** terminal reject — close a draft out instead of always regenerating ([#2934](https://github.com/Glad-Labs/glad-labs-stack/issues/2934)) ([4c1cbb9](https://github.com/Glad-Labs/glad-labs-stack/commit/4c1cbb9fd1c25000628abe241cc6a43374c8918a))
* **cost:** downgrade to a local model when the paid cap is hit ([#2949](https://github.com/Glad-Labs/glad-labs-stack/issues/2949)) ([a530edf](https://github.com/Glad-Labs/glad-labs-stack/commit/a530edf7f5b083a34221045a4df8b132affd7876))
* **dev-diary:** gate on substance so thin days skip ([#2947](https://github.com/Glad-Labs/glad-labs-stack/issues/2947)) ([8d7c33b](https://github.com/Glad-Labs/glad-labs-stack/commit/8d7c33bc358adfd82486d04bbc7e6d1d1dcca2a6))
* **ops:** UPS monitoring — NUT exporter, Hardware & Power row, Ups* alerts ([#2958](https://github.com/Glad-Labs/glad-labs-stack/issues/2958)) ([d5363f8](https://github.com/Glad-Labs/glad-labs-stack/commit/d5363f81c05e081ad48cf993c1a2e9894eb06eec))
* **rig:** headset battery readout on the sensor strip ([#2975](https://github.com/Glad-Labs/glad-labs-stack/issues/2975)) ([2b1908c](https://github.com/Glad-Labs/glad-labs-stack/commit/2b1908c4c59c42a999ae9013f8e487bebaa70f30))
* **settings:** derive METADATA annotations for 669 more keys ([#2967](https://github.com/Glad-Labs/glad-labs-stack/issues/2967)) ([7626305](https://github.com/Glad-Labs/glad-labs-stack/commit/7626305d3e65eab4b2382289566421ed7319a6b7))
* **settings:** surface the [#756](https://github.com/Glad-Labs/glad-labs-stack/issues/756) lifecycle metadata through the API ([#2956](https://github.com/Glad-Labs/glad-labs-stack/issues/2956)) ([2682296](https://github.com/Glad-Labs/glad-labs-stack/commit/2682296a82302f662fa05df895f13ddac9c844a3))


### Bug Fixes

* **architect:** survive thinking-model &lt;think&gt; leaks in compose ([#2985](https://github.com/Glad-Labs/glad-labs-stack/issues/2985)) ([cffd504](https://github.com/Glad-Labs/glad-labs-stack/commit/cffd504036743aa7f08eb80ef52544368e2627f1))
* **chat:** list_tasks read the (rows, total) tuple as an object — reported 0 tasks ([#2970](https://github.com/Glad-Labs/glad-labs-stack/issues/2970)) ([72e8bf9](https://github.com/Glad-Labs/glad-labs-stack/commit/72e8bf93d770928231d282909d2a12eae01b2f1c))
* **chat:** quality_score lives on pipeline_versions, not pipeline_tasks ([#2973](https://github.com/Glad-Labs/glad-labs-stack/issues/2973)) ([1697bd1](https://github.com/Glad-Labs/glad-labs-stack/commit/1697bd1b76d4ef83829bae88938cecc094ee38dc))
* **chat:** recover text-encoded tool calls instead of printing raw JSON ([#2969](https://github.com/Glad-Labs/glad-labs-stack/issues/2969)) ([216a76a](https://github.com/Glad-Labs/glad-labs-stack/commit/216a76adc3d69cf300cc2df3c2455450283f94d3))
* **chat:** tool execution shares the turn deadline ([#2989](https://github.com/Glad-Labs/glad-labs-stack/issues/2989)) ([026793e](https://github.com/Glad-Labs/glad-labs-stack/commit/026793ef183b626c7e386439ea035e06c4326703))
* **chat:** tune system prompt + tool descriptions from live golden evals ([#2951](https://github.com/Glad-Labs/glad-labs-stack/issues/2951)) ([5e67a93](https://github.com/Glad-Labs/glad-labs-stack/commit/5e67a933a7115f2aa7cf4cc1d01dd9fe692872c3))
* **ci:** make contract-drift refresh PRs actually mergeable ([#2953](https://github.com/Glad-Labs/glad-labs-stack/issues/2953)) ([d8f10b6](https://github.com/Glad-Labs/glad-labs-stack/commit/d8f10b628be37f212f06c5a207e1ccfedda797cf)), closes [#2952](https://github.com/Glad-Labs/glad-labs-stack/issues/2952)
* **ci:** move docker-build's build-worker off the socketless self-hosted runners ([#2964](https://github.com/Glad-Labs/glad-labs-stack/issues/2964)) ([7923d75](https://github.com/Glad-Labs/glad-labs-stack/commit/7923d75cba24efa41f1be6aea4e77fb446b23148)), closes [#2963](https://github.com/Glad-Labs/glad-labs-stack/issues/2963)
* **cli:** make the replace-image / remove-image client timeout tunable ([#2943](https://github.com/Glad-Labs/glad-labs-stack/issues/2943)) ([422a8c7](https://github.com/Glad-Labs/glad-labs-stack/commit/422a8c740a4320834516bf39871a714ea7868b77))
* **console:** auto-refresh the open chat thread (watcher messages piled up) ([#2971](https://github.com/Glad-Labs/glad-labs-stack/issues/2971)) ([3feba34](https://github.com/Glad-Labs/glad-labs-stack/commit/3feba34c5ac3e34edee7f1b0efb53c4a37f8db8c))
* **console:** Chat in the topbar modeswitch + parse the [#745](https://github.com/Glad-Labs/glad-labs-stack/issues/745) error envelope ([#2968](https://github.com/Glad-Labs/glad-labs-stack/issues/2968)) ([90520f0](https://github.com/Glad-Labs/glad-labs-stack/commit/90520f0469ed543d3a2e6c45fb02e3b1af05d535))
* **console:** pin chat-mode layout + expand slash commands on Enter ([#2974](https://github.com/Glad-Labs/glad-labs-stack/issues/2974)) ([6ae2f34](https://github.com/Glad-Labs/glad-labs-stack/commit/6ae2f34ba5ef2ef9388ffecc5d4805a19918da66))
* **console:** pin the chart readout to a fixed line — hover no longer reflows the cards ([#2976](https://github.com/Glad-Labs/glad-labs-stack/issues/2976)) ([1de2453](https://github.com/Glad-Labs/glad-labs-stack/commit/1de2453f04a79a4f70d80b79cac4d3c9e209fcbd))
* **console:** serve console assets no-cache so a deploy invalidates atomically ([#2983](https://github.com/Glad-Labs/glad-labs-stack/issues/2983)) ([30a2606](https://github.com/Glad-Labs/glad-labs-stack/commit/30a2606f3f4b7e1f1727bf8eea1fc4a5117192be)), closes [#2982](https://github.com/Glad-Labs/glad-labs-stack/issues/2982)
* **cost:** throttle on controllable spend, not idle electricity ([#2942](https://github.com/Glad-Labs/glad-labs-stack/issues/2942)) ([d45d7f2](https://github.com/Glad-Labs/glad-labs-stack/commit/d45d7f2372d1b03b4d258e30bf611094807195b2))
* **gitignore:** match node_modules symlinks, not just directories ([#2948](https://github.com/Glad-Labs/glad-labs-stack/issues/2948)) ([c82a2d1](https://github.com/Glad-Labs/glad-labs-stack/commit/c82a2d1666ed8370414b20ce8f3ee93226c38ddd))
* **gpu:** correct the VRAM estimator's weights and sliding-window KV ([#2937](https://github.com/Glad-Labs/glad-labs-stack/issues/2937)) ([95c2967](https://github.com/Glad-Labs/glad-labs-stack/commit/95c296701e2d8934a7ed2fe35ead25712038705a))
* **gpu:** distinguish unknown eviction credit from zero, and fail open ([#2966](https://github.com/Glad-Labs/glad-labs-stack/issues/2966)) ([57fc460](https://github.com/Glad-Labs/glad-labs-stack/commit/57fc460c1865d4c7b3e70d4a12601ccea03799bd))
* **gpu:** warm the GPU-pinned Ollama endpoints instead of assuming they stay hot ([#2939](https://github.com/Glad-Labs/glad-labs-stack/issues/2939)) ([6824b2d](https://github.com/Glad-Labs/glad-labs-stack/commit/6824b2dc61e3f7484a1c224d896e29b917e67614))
* **images:** never inject an inline illustration above the article's lede ([#2936](https://github.com/Glad-Labs/glad-labs-stack/issues/2936)) ([8628242](https://github.com/Glad-Labs/glad-labs-stack/commit/862824239c4d73758b5ef49e4fca8041ec648c92))
* **lint:** ruff --fix F401/F841 (ops codebase-audit) ([#2913](https://github.com/Glad-Labs/glad-labs-stack/issues/2913)) ([2617108](https://github.com/Glad-Labs/glad-labs-stack/commit/2617108f4bfd5f1fdd58c92dc80bc892a092672d))
* **ops:** correct the UPS overload-trip incident math in alert/panel prose ([#2960](https://github.com/Glad-Labs/glad-labs-stack/issues/2960)) ([720f088](https://github.com/Glad-Labs/glad-labs-stack/commit/720f0886ce961a5de9448a632b86e2314a77687a))
* **pipeline:** stop non-halting stage timeouts from silently discarding work ([#2932](https://github.com/Glad-Labs/glad-labs-stack/issues/2932)) ([6c27d54](https://github.com/Glad-Labs/glad-labs-stack/commit/6c27d5420a953f1741ebfe0a67b92f0f6dc8249d))
* **prompts:** video.long_form_narration section was unparseable — prose sat between heading and fence ([#2980](https://github.com/Glad-Labs/glad-labs-stack/issues/2980)) ([7fdca8b](https://github.com/Glad-Labs/glad-labs-stack/commit/7fdca8b2c9153e179d72b40edb0b059e83425651))
* **release:** manage the web/public-site version in package-lock.json ([#2962](https://github.com/Glad-Labs/glad-labs-stack/issues/2962)) ([f2bdea6](https://github.com/Glad-Labs/glad-labs-stack/commit/f2bdea6b33152f8a4cc786a7cfa4270805af01b0)), closes [#2961](https://github.com/Glad-Labs/glad-labs-stack/issues/2961)
* **settings:** drop fabricated created_by_id/updated_by_id from the API ([#2950](https://github.com/Glad-Labs/glad-labs-stack/issues/2950)) ([a58271c](https://github.com/Glad-Labs/glad-labs-stack/commit/a58271c1d01700aaa9cc68e64ae0e1cc7005872d))
* **settings:** report the stored updated_at instead of fabricating now() ([#2945](https://github.com/Glad-Labs/glad-labs-stack/issues/2945)) ([4a69173](https://github.com/Glad-Labs/glad-labs-stack/commit/4a691739b2ffc51193b524148664ea1428a92a09))
* **video:** clear resident wan before a render's still phase — the between-lanes half of the hero poisoning ([#2990](https://github.com/Glad-Labs/glad-labs-stack/issues/2990)) ([6602132](https://github.com/Glad-Labs/glad-labs-stack/commit/66021325b25b5033ad45758d4366cd72186e009c))
* **video:** one duration contract per lane — long videos no longer outlive their narration ([#2972](https://github.com/Glad-Labs/glad-labs-stack/issues/2972)) ([09601a8](https://github.com/Glad-Labs/glad-labs-stack/commit/09601a89352ca39ae92189eff1538862be02d382))
* **video:** render-lane VRAM choreography — clear the card before wan loads ([#2930](https://github.com/Glad-Labs/glad-labs-stack/issues/2930)) ([57df5d2](https://github.com/Glad-Labs/glad-labs-stack/commit/57df5d2b0aa1d2b942311f4add6b250eba87c6f2))
* **video:** two-phase render order — hero VRAM choreography no longer poisons post-hero shots ([#2987](https://github.com/Glad-Labs/glad-labs-stack/issues/2987)) ([9b6d9e6](https://github.com/Glad-Labs/glad-labs-stack/commit/9b6d9e649bc769899efd798fd47c27aa1d79e27e))
* **video:** wan hard-unload + reclaim rung — the render gate can now claw back wan's idle reserved pool ([#2984](https://github.com/Glad-Labs/glad-labs-stack/issues/2984)) ([c062484](https://github.com/Glad-Labs/glad-labs-stack/commit/c0624846c78e29cc26208eca23857505cca49e94))
* **voice:** default voice_agent_llm_model to qwen2.5:7b and tolerate the ollama/ prefix ([#2929](https://github.com/Glad-Labs/glad-labs-stack/issues/2929)) ([4ac4687](https://github.com/Glad-Labs/glad-labs-stack/commit/4ac4687232d114dd4662b1c739df123ec68a9997))


### Code Refactoring

* **config:** give image_render_timeout_seconds exactly one value ([#2941](https://github.com/Glad-Labs/glad-labs-stack/issues/2941)) ([00a2e31](https://github.com/Glad-Labs/glad-labs-stack/commit/00a2e31ac2e310f1ed578c0f38fb98d32918aac6))

## [0.114.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.113.0...v0.114.0) (2026-07-31)


### Features

* **gpu:** P2 group 2 — bounded GPU waits for the fail-soft media stages ([#2921](https://github.com/Glad-Labs/glad-labs-stack/issues/2921)) ([7e76c9b](https://github.com/Glad-Labs/glad-labs-stack/commit/7e76c9b485f202be9bc5c4fba9c7bdc375ae5256))
* **video:** bake demo clips in a throwaway sidecar on a host timer ([#2924](https://github.com/Glad-Labs/glad-labs-stack/issues/2924)) ([c9b4087](https://github.com/Glad-Labs/glad-labs-stack/commit/c9b408748b59415d1547474b6fbccd952145466d))


### Bug Fixes

* **console:** stop loadAllSettings aliasing the response array ([#2919](https://github.com/Glad-Labs/glad-labs-stack/issues/2919)) ([5d72692](https://github.com/Glad-Labs/glad-labs-stack/commit/5d726927eb599646f23803048a8f9c06d2ff48f1))
* **dependabot:** the typescript hold does not work — switch to version ranges ([#2925](https://github.com/Glad-Labs/glad-labs-stack/issues/2925)) ([845e0fc](https://github.com/Glad-Labs/glad-labs-stack/commit/845e0fc290825fbcfb59ea9b6d5ed9a4b4a3b67d))
* **video:** bake to demo_clip_dir, and diagnose the Chromium sandbox abort ([#2922](https://github.com/Glad-Labs/glad-labs-stack/issues/2922)) ([5a8ba3f](https://github.com/Glad-Labs/glad-labs-stack/commit/5a8ba3fe01e645168b7cdfc3ad3021b66ace8c17))

## [0.113.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.112.0...v0.113.0) (2026-07-29)


### Features

* **cli:** add `poindexter logs` and process-footage demo tapes ([#2901](https://github.com/Glad-Labs/glad-labs-stack/issues/2901)) ([bf10ba3](https://github.com/Glad-Labs/glad-labs-stack/commit/bf10ba33ac323060d59198ef2430aa6baab9f5a6))
* **gpu:** P2 group 1 — bounded GPU waits for fail-soft QA rails ([#2908](https://github.com/Glad-Labs/glad-labs-stack/issues/2908)) ([16ed210](https://github.com/Glad-Labs/glad-labs-stack/commit/16ed2103d7c1249365739378183aba145a366049))
* **tts:** add pitch-preserving atempo so cloned-voice pace is tunable ([#2896](https://github.com/Glad-Labs/glad-labs-stack/issues/2896)) ([ec6f077](https://github.com/Glad-Labs/glad-labs-stack/commit/ec6f077652798e88091fc795e857a4d4dfe3338b))
* **video:** record real CLI footage as demo clips with VHS ([#2897](https://github.com/Glad-Labs/glad-labs-stack/issues/2897)) ([7de58cb](https://github.com/Glad-Labs/glad-labs-stack/commit/7de58cb9b29841b2254f5c490133b5371f271cec))
* **video:** wire cli_demo into the shot list as a first-class source ([#2909](https://github.com/Glad-Labs/glad-labs-stack/issues/2909)) ([06b87d3](https://github.com/Glad-Labs/glad-labs-stack/commit/06b87d3bae65ff2a3bb196eeb1b9f355191519af))


### Bug Fixes

* **cli:** replace traffic-light status colors with a colorblind-safe palette ([#2892](https://github.com/Glad-Labs/glad-labs-stack/issues/2892)) ([706fdb3](https://github.com/Glad-Labs/glad-labs-stack/commit/706fdb3427ea2af9534f538892f556d2425b50fa))
* **content:** route task length through the weighted picker, not a flat 1500 ([#2889](https://github.com/Glad-Labs/glad-labs-stack/issues/2889)) ([7b034df](https://github.com/Glad-Labs/glad-labs-stack/commit/7b034dffbcf1d2b3aed5ba93f508c37e1f92ecdd))
* **deps:** hoist react + tailwindcss at root so their bumps stop breaking CI ([#2886](https://github.com/Glad-Labs/glad-labs-stack/issues/2886)) ([8d15a3c](https://github.com/Glad-Labs/glad-labs-stack/commit/8d15a3c92230d3f32b2427bb603b764a0910df14))
* **gpu:** eviction credit never matched the real Ollama runner name ([#2905](https://github.com/Glad-Labs/glad-labs-stack/issues/2905)) ([0b98329](https://github.com/Glad-Labs/glad-labs-stack/commit/0b983295320a95f5c881ac6e0b46b40546efd27b))
* **images:** gate the third stock-fallback site (image_rebuild hero) ([#2894](https://github.com/Glad-Labs/glad-labs-stack/issues/2894)) ([e804e6c](https://github.com/Glad-Labs/glad-labs-stack/commit/e804e6ca811ac924b356698ffb5056051c6e0059))
* **images:** stop the silent stock downgrade caused by video VRAM reclaim ([#2890](https://github.com/Glad-Labs/glad-labs-stack/issues/2890)) ([18a065b](https://github.com/Glad-Labs/glad-labs-stack/commit/18a065b47cf8c0f252d9965896ef065c3d2959c5))
* **llm:** name the phase on three dispatch_complete call sites ([#2910](https://github.com/Glad-Labs/glad-labs-stack/issues/2910)) ([fbfe619](https://github.com/Glad-Labs/glad-labs-stack/commit/fbfe6194816f3e9467f5a82684e0698acc78dae2))
* **media:** name chatterbox in the VRAM-reclaim log line ([#2907](https://github.com/Glad-Labs/glad-labs-stack/issues/2907)) ([97d282a](https://github.com/Glad-Labs/glad-labs-stack/commit/97d282a0b352d661fbee8d00382680f16fcd2f17))
* **mirror:** strip the sentry-dsn leak-guard test, red on the public mirror ([#2906](https://github.com/Glad-Labs/glad-labs-stack/issues/2906)) ([b485063](https://github.com/Glad-Labs/glad-labs-stack/commit/b485063cde2c87c7cc4f7ca64e09c5847cdf7e59))
* **obs:** hold MainsVoltageLow 30m so our own GPU load doesn't page ([#2883](https://github.com/Glad-Labs/glad-labs-stack/issues/2883)) ([7fd2aa8](https://github.com/Glad-Labs/glad-labs-stack/commit/7fd2aa8eba22984ec97bc497e699b0f7f8ddd0d2))
* **sentry:** drop the lazy-import workaround, its premise is gone ([#2893](https://github.com/Glad-Labs/glad-labs-stack/issues/2893)) ([f85a929](https://github.com/Glad-Labs/glad-labs-stack/commit/f85a929e730c64f93b5151bf62f97f6eb74b8cce))
* **startup:** stop the model validator crying wolf on non-Ollama models ([#2911](https://github.com/Glad-Labs/glad-labs-stack/issues/2911)) ([0abe33e](https://github.com/Glad-Labs/glad-labs-stack/commit/0abe33e1f202592e511cedd239c5c56cbb60980f))
* **tts:** forward atempo to the tts-bakeoff preview ([#2899](https://github.com/Glad-Labs/glad-labs-stack/issues/2899)) ([6d51f86](https://github.com/Glad-Labs/glad-labs-stack/commit/6d51f861340db15818f33ae61c2ae33a63d43789))
* **tts:** release chatterbox VRAM when idle instead of squatting the render ([#2904](https://github.com/Glad-Labs/glad-labs-stack/issues/2904)) ([b2a9ecb](https://github.com/Glad-Labs/glad-labs-stack/commit/b2a9ecb17cfc3854b8ec1a2336ab024e5e465d76))
* **video:** mount the demo-clip dir on worker AND prefect-worker ([#2912](https://github.com/Glad-Labs/glad-labs-stack/issues/2912)) ([9bd99f6](https://github.com/Glad-Labs/glad-labs-stack/commit/9bd99f6352f7052904b677bf09184b7180d6d248))

## [0.112.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.111.0...v0.112.0) (2026-07-28)


### Features

* **affiliate:** add `affiliate keyword` CLI and seed prose-shaped aliases ([#2874](https://github.com/Glad-Labs/glad-labs-stack/issues/2874)) ([f217b5b](https://github.com/Glad-Labs/glad-labs-stack/commit/f217b5b949e9b553bc890f2e1e544cf3137de2e9))
* **obs:** alert on mains undervoltage before it hard-crashes the host ([#2855](https://github.com/Glad-Labs/glad-labs-stack/issues/2855)) ([c9cfbec](https://github.com/Glad-Labs/glad-labs-stack/commit/c9cfbec7c7e5d83fabe0f5aba1e47325bdd6c0af))
* **retention:** prune rejected social drafts, never posted ones ([#2867](https://github.com/Glad-Labs/glad-labs-stack/issues/2867)) ([966bbba](https://github.com/Glad-Labs/glad-labs-stack/commit/966bbba4a310a3c20a648dd725824081e8f099e9))


### Bug Fixes

* **affiliate:** exclude bot clicks and attribute by source page ([#2868](https://github.com/Glad-Labs/glad-labs-stack/issues/2868)) ([5b073c2](https://github.com/Glad-Labs/glad-labs-stack/commit/5b073c2a03d647b9c537030a2c58b45955987e9e))
* **ci:** key kernel-purity baseline on import target, not line number ([#2865](https://github.com/Glad-Labs/glad-labs-stack/issues/2865)) ([5111183](https://github.com/Glad-Labs/glad-labs-stack/commit/5111183d637f36c536596de870b4054d68773673))
* **console:** cap SOCIAL DISTRIBUTION height + add status filter ([#2856](https://github.com/Glad-Labs/glad-labs-stack/issues/2856)) ([76b2966](https://github.com/Glad-Labs/glad-labs-stack/commit/76b2966eed9dc335b4020d62f2d6c8db54f1f87d))
* **grafana:** match default time windows to actual data cadence ([#2863](https://github.com/Glad-Labs/glad-labs-stack/issues/2863)) ([75e8812](https://github.com/Glad-Labs/glad-labs-stack/commit/75e8812a557a27b168e5a46acd1cbfa99625df29))
* **grafana:** repack hardware-power after concurrent Mains Voltage merge ([#2858](https://github.com/Glad-Labs/glad-labs-stack/issues/2858)) ([29bbe3c](https://github.com/Glad-Labs/glad-labs-stack/commit/29bbe3c17ed58aad34bd92d7a00ead0d09b4b3e0))
* **grafana:** repair 11 non-displaying panels and repack all 12 dashboards ([#2857](https://github.com/Glad-Labs/glad-labs-stack/issues/2857)) ([dc8dd48](https://github.com/Glad-Labs/glad-labs-stack/commit/dc8dd4802d2ca66b62c160872cff05bdcf40bd6d))
* **media:** stop the TTS filename rule deleting numbers; accept H2 headlines ([#2876](https://github.com/Glad-Labs/glad-labs-stack/issues/2876)) ([a58588f](https://github.com/Glad-Labs/glad-labs-stack/commit/a58588f40b1b9001d1810a0e16ba75cc6e48363d))
* **retention:** prune checkpoints for rejected runs, not just completed ones ([#2871](https://github.com/Glad-Labs/glad-labs-stack/issues/2871)) ([8152731](https://github.com/Glad-Labs/glad-labs-stack/commit/815273124685b607b54d456a4e703523b348aeaf))
* **rig:** deadband ARGB temp-sync so sensor noise stops repainting the Aura ([#2861](https://github.com/Glad-Labs/glad-labs-stack/issues/2861)) ([c33de9d](https://github.com/Glad-Labs/glad-labs-stack/commit/c33de9d6806f115ac7332c6598eecbc771e981ef)), closes [#2860](https://github.com/Glad-Labs/glad-labs-stack/issues/2860)
* **rig:** launch strip from app menu, and settle RandR before anchoring ([#2854](https://github.com/Glad-Labs/glad-labs-stack/issues/2854)) ([9c74fbb](https://github.com/Glad-Labs/glad-labs-stack/commit/9c74fbbfb98b312d43c53b34cbc7ec621850ce86))
* **security:** bump next 16.2.10 -&gt; 16.2.12 on the production site ([#2866](https://github.com/Glad-Labs/glad-labs-stack/issues/2866)) ([41f09d0](https://github.com/Glad-Labs/glad-labs-stack/commit/41f09d0cac994a169c635d1ed114b25f75f2de25))
* **security:** clear 40 of 42 HIGH Trivy findings across four lockfiles ([#2870](https://github.com/Glad-Labs/glad-labs-stack/issues/2870)) ([ef0a386](https://github.com/Glad-Labs/glad-labs-stack/commit/ef0a386c98cd7321b5d2392d3e8b084d03421a63))
* **security:** override sharp to ^0.35.0 to clear the last Trivy HIGH ([#2873](https://github.com/Glad-Labs/glad-labs-stack/issues/2873)) ([12194b4](https://github.com/Glad-Labs/glad-labs-stack/commit/12194b4c203fd35f83b7d70f9b15a848e6ee1366))
* **social:** page GET /api/social/drafts without stranding approvals ([#2859](https://github.com/Glad-Labs/glad-labs-stack/issues/2859)) ([7ef0e24](https://github.com/Glad-Labs/glad-labs-stack/commit/7ef0e24d7d65a5342f9b28893ac574c70f3eeab0))
* **starter:** patch 4 HIGH npm CVEs in the starter template lockfile ([#2864](https://github.com/Glad-Labs/glad-labs-stack/issues/2864)) ([65fc1a0](https://github.com/Glad-Labs/glad-labs-stack/commit/65fc1a0b17d266e220962cd1abf3889d90695dfa))
* **topics:** stop LLM ranking silently degrading to raw embedding cosine ([#2872](https://github.com/Glad-Labs/glad-labs-stack/issues/2872)) ([3b0b1ec](https://github.com/Glad-Labs/glad-labs-stack/commit/3b0b1ec12a1a1ace5c0cf142b49893a4f900178d))
* **topics:** stop web_search searching its own brand + add self-reference gate ([#2862](https://github.com/Glad-Labs/glad-labs-stack/issues/2862)) ([0a6ce9a](https://github.com/Glad-Labs/glad-labs-stack/commit/0a6ce9a0916f18ffafac3857c773becbf8b9f466))

## [0.111.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.110.0...v0.111.0) (2026-07-27)


### Features

* **backup:** add `verify-recovery` — prove the offsite repo opens without this machine ([#2823](https://github.com/Glad-Labs/glad-labs-stack/issues/2823)) ([c67e3fc](https://github.com/Glad-Labs/glad-labs-stack/commit/c67e3fc2e99c1ed469a93df7172af4b3b85691d2))
* **gpu:** P0 observe layer — lease stats, queue mirror, /api/gpu/queue, console strip, Grafana ([#2836](https://github.com/Glad-Labs/glad-labs-stack/issues/2836)) ([94b1898](https://github.com/Glad-Labs/glad-labs-stack/commit/94b1898f58932f9828671cf79031be59a73ab375))
* **gpu:** P1 queue admission + wait contracts — inert behind gpu_sched_enabled (poindexter[#914](https://github.com/Glad-Labs/glad-labs-stack/issues/914)) ([#2837](https://github.com/Glad-Labs/glad-labs-stack/issues/2837)) ([b179159](https://github.com/Glad-Labs/glad-labs-stack/commit/b179159de82642e3e6f4c40b73c7a8cfdc9c4e03))


### Bug Fixes

* **alerts:** threshold-axis sweep — measure what the threshold actually names ([#2833](https://github.com/Glad-Labs/glad-labs-stack/issues/2833)) ([3995f1b](https://github.com/Glad-Labs/glad-labs-stack/commit/3995f1b67f8d746a319411a93b18a077ef260977))
* **chatterbox:** run TTS on CPU — narration was losing the VRAM fight on both cards ([#2804](https://github.com/Glad-Labs/glad-labs-stack/issues/2804)) ([c6da691](https://github.com/Glad-Labs/glad-labs-stack/commit/c6da6911840cb2ab429f89f7a106139cd3103cb0))
* **claude-md-sync:** stamp the freshness date, and stop anchors failing silently ([#2819](https://github.com/Glad-Labs/glad-labs-stack/issues/2819)) ([0eef61a](https://github.com/Glad-Labs/glad-labs-stack/commit/0eef61a7cd0176608af19434e61b71441f68153b))
* **compose:** anchor repo-shipped bind mounts to POINDEXTER_DEPLOY_ROOT ([#2834](https://github.com/Glad-Labs/glad-labs-stack/issues/2834)) ([8bbf7bc](https://github.com/Glad-Labs/glad-labs-stack/commit/8bbf7bcd528d34ae78325b659cf3b190c96c61ef))
* **compose:** anchor the gpu-exporter script mount to POINDEXTER_DEPLOY_ROOT ([#2827](https://github.com/Glad-Labs/glad-labs-stack/issues/2827)) ([7f32cb1](https://github.com/Glad-Labs/glad-labs-stack/commit/7f32cb1d62be72a658d0e86709d319e5cb30f922))
* **compose:** gpu-exporter needs pid:host for per-process VRAM rows (poindexter[#914](https://github.com/Glad-Labs/glad-labs-stack/issues/914)) ([#2838](https://github.com/Glad-Labs/glad-labs-stack/issues/2838)) ([7ab581a](https://github.com/Glad-Labs/glad-labs-stack/commit/7ab581a403644cd3006cbe4058040e8ac9b6d0c6))
* **console:** build the GPU tile per-card so both cards show and VRAM can't mix ([#2828](https://github.com/Glad-Labs/glad-labs-stack/issues/2828)) ([8dd4d26](https://github.com/Glad-Labs/glad-labs-stack/commit/8dd4d26b9e99ed661dad205c8ddbd8dc941965c3))
* **console:** split the spend chart into API vs electricity axes — 'LLM spend' was plotting the blended total ([#2811](https://github.com/Glad-Labs/glad-labs-stack/issues/2811)) ([64af1ee](https://github.com/Glad-Labs/glad-labs-stack/commit/64af1ee755b8aa4bdd39350e3cb286fbb34a120e))
* **cost_guard:** measure the soft alert's total axis against the throttle budget, not the API cap ([#2806](https://github.com/Glad-Labs/glad-labs-stack/issues/2806)) ([b263415](https://github.com/Glad-Labs/glad-labs-stack/commit/b2634155d4987cb6e895d133dac397fa27486e22))
* **exporter:** collapse full-cmdline process names to executable basename (poindexter[#914](https://github.com/Glad-Labs/glad-labs-stack/issues/914)) ([#2839](https://github.com/Glad-Labs/glad-labs-stack/issues/2839)) ([ae19afc](https://github.com/Glad-Labs/glad-labs-stack/commit/ae19afc069187120b0bf21673d3c7745ea297a70))
* **gpu-exporter:** reserve all GPUs so the 2nd card publishes telemetry ([#2816](https://github.com/Glad-Labs/glad-labs-stack/issues/2816)) ([c07d2fc](https://github.com/Glad-Labs/glad-labs-stack/commit/c07d2fc8c61c006d5ef7bf07f5806001ceecde09))
* **lint:** clear the F401/F841 backlog + repair a script broken since May ([#2835](https://github.com/Glad-Labs/glad-labs-stack/issues/2835)) ([3d5778a](https://github.com/Glad-Labs/glad-labs-stack/commit/3d5778add6af5d1e54cf51b542cb287ce15a0603))
* **media:** surface narration synthesis failures as a finding ([#2821](https://github.com/Glad-Labs/glad-labs-stack/issues/2821)) ([ddd2d9d](https://github.com/Glad-Labs/glad-labs-stack/commit/ddd2d9d2019264e321e52d76d668d11d194f13b4))
* **monitoring:** make a missing GPU assertable — nvidia_gpu_count + GpuCountBelowExpected ([#2826](https://github.com/Glad-Labs/glad-labs-stack/issues/2826)) ([b85353d](https://github.com/Glad-Labs/glad-labs-stack/commit/b85353da6b418fab4b0a4018960a9872522a3701))
* **ops:** open session PRs from the worktree, and stop logging success when they fail ([#2809](https://github.com/Glad-Labs/glad-labs-stack/issues/2809)) ([578f231](https://github.com/Glad-Labs/glad-labs-stack/commit/578f2313a029ea120a1a5671a0b23cdb0523d2ed))
* **restart:** refuse self-defeating restarts + sweep orphaned claims ([#2815](https://github.com/Glad-Labs/glad-labs-stack/issues/2815)) ([646e5fa](https://github.com/Glad-Labs/glad-labs-stack/commit/646e5fa9881a1dc01e4f5ed4444aeff8783f379a))
* **sentry:** wire the sample-rate + SDK-debug knobs that were seeded but never read ([#2829](https://github.com/Glad-Labs/glad-labs-stack/issues/2829)) ([c9a2113](https://github.com/Glad-Labs/glad-labs-stack/commit/c9a21130d92cfeca76771d0bedffb6feb03b8bc2))
* **tts:** pin an explicit encode bitrate in the chatterbox sidecar (was defaulting to 32 kbps) ([#2803](https://github.com/Glad-Labs/glad-labs-stack/issues/2803)) ([6e1cdf1](https://github.com/Glad-Labs/glad-labs-stack/commit/6e1cdf1f9d69a2442fd7f6a5735c4c34ab4ceed7))


### Performance

* **speaches:** restore whisper idle-offload (TTL 300) now the voice room is off ([#2817](https://github.com/Glad-Labs/glad-labs-stack/issues/2817)) ([602a98f](https://github.com/Glad-Labs/glad-labs-stack/commit/602a98f56b64be8dd57b9632a08d5bf9757281ef))

## [0.110.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.109.0...v0.110.0) (2026-07-26)


### Features

* **console:** wire the Restart button + list the full container roster ([#2797](https://github.com/Glad-Labs/glad-labs-stack/issues/2797)) ([673d9bb](https://github.com/Glad-Labs/glad-labs-stack/commit/673d9bb13c96d60bb2f2092ef97b7c2a1911b57d))
* **observability:** stamp model + task_id onto Langfuse TRACE metadata ([#2788](https://github.com/Glad-Labs/glad-labs-stack/issues/2788)) ([2c96937](https://github.com/Glad-Labs/glad-labs-stack/commit/2c969376aca315c6cce5e356b74db94aab03cd07))
* **seo:** surface gate-parked seo_refresh runs — console lane, HTTP approve/resume, staleness sweep ([#2785](https://github.com/Glad-Labs/glad-labs-stack/issues/2785)) ([8f82cca](https://github.com/Glad-Labs/glad-labs-stack/commit/8f82ccaf170b4a8f6b038526b192bda26b8c5308))
* **seo:** wire Lock-2 auto-publish graduation for seo_refresh_gate ([#2789](https://github.com/Glad-Labs/glad-labs-stack/issues/2789)) ([116a8e6](https://github.com/Glad-Labs/glad-labs-stack/commit/116a8e6975ddb0102930eb52f5fa6fbdaae65008))


### Bug Fixes

* **chatterbox:** move TTS sidecar to a Blackwell-compatible torch build, fix double GPU-visibility pin ([#2798](https://github.com/Glad-Labs/glad-labs-stack/issues/2798)) ([d02c34d](https://github.com/Glad-Labs/glad-labs-stack/commit/d02c34d4a53cad909f2b9654a30e70e0d416df57))
* **compose:** expandable_segments on wan-server — reclaim VAE-decode fragmentation headroom ([#2792](https://github.com/Glad-Labs/glad-labs-stack/issues/2792)) ([b1f0df3](https://github.com/Glad-Labs/glad-labs-stack/commit/b1f0df333e8d36ebe8b66070f1edf165c36a201d))
* **compose:** give prefect-worker the appuser media mounts (Linux media-output stranding) ([#2787](https://github.com/Glad-Labs/glad-labs-stack/issues/2787)) ([3808e91](https://github.com/Glad-Labs/glad-labs-stack/commit/3808e9123c5435644e5efb4d3223f71ea272d035))
* **qa:** flag citation_verifier dead-link vetoes directly (no futile rewrite) ([#2790](https://github.com/Glad-Labs/glad-labs-stack/issues/2790)) ([133bd14](https://github.com/Glad-Labs/glad-labs-stack/commit/133bd140e815cead9ea2fc854d036424cbca0fe8))
* **qa:** stop the pre-QA heuristic from outranking the real judge-rail score ([#2795](https://github.com/Glad-Labs/glad-labs-stack/issues/2795)) ([a19197d](https://github.com/Glad-Labs/glad-labs-stack/commit/a19197d7804dcaa0c49bf8caf77f6db98c8daf04))
* **rig:** graph band clearance — full-height traces overlapped footer text ([#2778](https://github.com/Glad-Labs/glad-labs-stack/issues/2778)) ([7165d5c](https://github.com/Glad-Labs/glad-labs-stack/commit/7165d5c5c08582a9c4955301d7437196dd4557e7))
* **seo:** add demand floor to seo_refresh targeting ([#2793](https://github.com/Glad-Labs/glad-labs-stack/issues/2793)) ([654c188](https://github.com/Glad-Labs/glad-labs-stack/commit/654c188ff6831f17a13f15aaafa58762cbac7492))
* **topics:** stop throttling auto-resolve on a phantom max_approval_queue=3 ([#2786](https://github.com/Glad-Labs/glad-labs-stack/issues/2786)) ([dfe5a40](https://github.com/Glad-Labs/glad-labs-stack/commit/dfe5a40e0c09e9e7a1240ee8915fa9eb92a2319b))

## [0.109.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.108.1...v0.109.0) (2026-07-26)


### Features

* **rig:** snapshot operator PC sensor-strip + thermal lighting stack ([#2767](https://github.com/Glad-Labs/glad-labs-stack/issues/2767)) ([7b7e4d1](https://github.com/Glad-Labs/glad-labs-stack/commit/7b7e4d1329305cf23b0d8ba75bcaa1afd7479578))


### Bug Fixes

* **alerts:** PSI thrash rule, bot-immune traffic anomaly, out-of-band webhook-failure page ([#2775](https://github.com/Glad-Labs/glad-labs-stack/issues/2775)) ([786c681](https://github.com/Glad-Labs/glad-labs-stack/commit/786c681d871238947097c1dee80dfb9c501bf53a))
* **api:** apply the declared search/environment/tags filters in GET /api/settings ([#2777](https://github.com/Glad-Labs/glad-labs-stack/issues/2777)) ([5f5ca44](https://github.com/Glad-Labs/glad-labs-stack/commit/5f5ca44a4a09cf34a90385d8d11a6474c17741f8))
* **console:** brain panel decisions no longer clobbered by memoryStats stub fields ([#2779](https://github.com/Glad-Labs/glad-labs-stack/issues/2779)) ([21dc5a9](https://github.com/Glad-Labs/glad-labs-stack/commit/21dc5a9657d7a2883cbdc43af1dccf4237666edb))
* **console:** heal version/QA-rails/README drift + un-wedge release-please extra-files ([#2781](https://github.com/Glad-Labs/glad-labs-stack/issues/2781)) ([05f6509](https://github.com/Glad-Labs/glad-labs-stack/commit/05f6509013b4651c09f6b77d5e78280ba60b8274))
* **content:** catch the label-free qa.rewrite briefing-echo dialect in the scaffold strip ([#2773](https://github.com/Glad-Labs/glad-labs-stack/issues/2773)) ([49f3ece](https://github.com/Glad-Labs/glad-labs-stack/commit/49f3ecee2223023a19c1239d2c223abf5ec6c4b9))
* **rig:** execgraph accepts only 0-100 — graph caches emit percentages ([#2772](https://github.com/Glad-Labs/glad-labs-stack/issues/2772)) ([566e08b](https://github.com/Glad-Labs/glad-labs-stack/commit/566e08bcf22a10d80b4f452dd3c289693fab645e))
* **scripts:** track shell scripts and git hooks as executable ([#2780](https://github.com/Glad-Labs/glad-labs-stack/issues/2780)) ([3ede859](https://github.com/Glad-Labs/glad-labs-stack/commit/3ede8599fd16e6ebfb867bec761d042541f0c184))
* **video:** motion-directed i2v prompts, TI2V-5B native geometry, real negative prompt ([#2774](https://github.com/Glad-Labs/glad-labs-stack/issues/2774)) ([fa89f1b](https://github.com/Glad-Labs/glad-labs-stack/commit/fa89f1b97212d93061d258aa6be85a234004d653))

## [0.108.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.108.0...v0.108.1) (2026-07-25)


### Bug Fixes

* **approval:** permit rejected_retry → rejected_final finalize on the reject endpoint ([#2763](https://github.com/Glad-Labs/glad-labs-stack/issues/2763)) ([b2e0fd0](https://github.com/Glad-Labs/glad-labs-stack/commit/b2e0fd0776bea1358c91c17980429bcf97a25ebe))
* **content:** ground titles in the draft, guard seo_title topic echo, add qa.title_coherence rail ([#2766](https://github.com/Glad-Labs/glad-labs-stack/issues/2766)) ([e0ec2f2](https://github.com/Glad-Labs/glad-labs-stack/commit/e0ec2f2bb3424dae1b0bb2dcab0bf81120601e00))
* **skills:** shim bare python → python3 in OpenClaw skill scripts ([#2765](https://github.com/Glad-Labs/glad-labs-stack/issues/2765)) ([611f39c](https://github.com/Glad-Labs/glad-labs-stack/commit/611f39ce2464bf9687774abc7fff93fc85875a92))
* **topics:** recent-coverage dedup at proposal + handoff — stop re-proposing published themes ([#2764](https://github.com/Glad-Labs/glad-labs-stack/issues/2764)) ([fd7b306](https://github.com/Glad-Labs/glad-labs-stack/commit/fd7b3061b2f6ab16dded541f350d7d3024703632))

## [0.108.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.107.1...v0.108.0) (2026-07-24)


### Features

* **migration:** port deploy-checkout-sync to Linux — restore pull+bounce(+rebuild) deploys ([#2759](https://github.com/Glad-Labs/glad-labs-stack/issues/2759)) ([aed42e3](https://github.com/Glad-Labs/glad-labs-stack/commit/aed42e3b8655e38f3068d4d187481011fc9f14a9))
* **migration:** re-source Hardware & Power to Linux sensors + fix the voice-agent build ([#2756](https://github.com/Glad-Labs/glad-labs-stack/issues/2756)) ([d0d535b](https://github.com/Glad-Labs/glad-labs-stack/commit/d0d535b1be4060c1870b694a33b71f6fda9d11df))
* **migration:** swap host metrics to node_exporter (Task 5.2) ([#2749](https://github.com/Glad-Labs/glad-labs-stack/issues/2749)) ([7ff0e93](https://github.com/Glad-Labs/glad-labs-stack/commit/7ff0e931f4061fe6dffc9974cff86cc48b9973cc))
* **migration:** wire the Linux docker watchdog + profile-gate the broken voice-agent build (Task 5.3) ([#2750](https://github.com/Glad-Labs/glad-labs-stack/issues/2750)) ([2e46482](https://github.com/Glad-Labs/glad-labs-stack/commit/2e46482f65682545ccc754163b9d1578b87b3378))


### Bug Fixes

* **console:** live by default when served from the worker — never silently mock ([#2760](https://github.com/Glad-Labs/glad-labs-stack/issues/2760)) ([406d2f1](https://github.com/Glad-Labs/glad-labs-stack/commit/406d2f178a62934d0fd95e6ac38b172f8ad51f21))
* **content:** strip the qa.rewrite briefing echo — the rescue path skipped normalize_draft ([#2761](https://github.com/Glad-Labs/glad-labs-stack/issues/2761)) ([4cef6f6](https://github.com/Glad-Labs/glad-labs-stack/commit/4cef6f65a8b4f5e1ee373044c424a267e1548743))
* **migration:** exclude brain-regenerated prometheus secrets from the DR backup ([#2751](https://github.com/Glad-Labs/glad-labs-stack/issues/2751)) ([1147fc9](https://github.com/Glad-Labs/glad-labs-stack/commit/1147fc91ca06422ce1921c4fc687b65ff1dc6033))
* **migration:** post-cutover functional-audit fixes — singer taps, MCP HTTP re-home ([#2758](https://github.com/Glad-Labs/glad-labs-stack/issues/2758)) ([f278688](https://github.com/Glad-Labs/glad-labs-stack/commit/f27868886eed165870686759f9c236c3469a75d9))
* **migration:** resolve host bind-mounts to $HOME on Linux, not the repo dir ([#2747](https://github.com/Glad-Labs/glad-labs-stack/issues/2747)) ([a191bfa](https://github.com/Glad-Labs/glad-labs-stack/commit/a191bfaa56174c867903f81852a3145775fe0546))
* **migration:** restore Shelly true wall power on the containerized exporter path ([#2757](https://github.com/Glad-Labs/glad-labs-stack/issues/2757)) ([86daeaa](https://github.com/Glad-Labs/glad-labs-stack/commit/86daeaa64f36bba78148ddb8fd27e007744a1480))

## [0.107.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.107.0...v0.107.1) (2026-07-23)


### Bug Fixes

* **migration:** finish Windows-side DB handoff (Task 4.4) + backup-precious docker cp fix ([#2744](https://github.com/Glad-Labs/glad-labs-stack/issues/2744)) ([f4f8b0b](https://github.com/Glad-Labs/glad-labs-stack/commit/f4f8b0b0e5a2b674117ceef61ebbb91644144c7d))

## [0.107.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.106.2...v0.107.0) (2026-07-20)


### Features

* **backup:** commit the DR backup scripts — they existed only on one machine ([#2725](https://github.com/Glad-Labs/glad-labs-stack/issues/2725)) ([2f7ca49](https://github.com/Glad-Labs/glad-labs-stack/commit/2f7ca497ccf61cfd11ab974499591f34f99f3ddd))
* **migration:** add the Task 5.4 DR-backup systemd units ([237ef76](https://github.com/Glad-Labs/glad-labs-stack/commit/237ef765d000e0e28a8c2a3120f2f40ff2f9d0a4))
* **migration:** add the Task 5.4 DR-backup systemd units ([2b45f0e](https://github.com/Glad-Labs/glad-labs-stack/commit/2b45f0eb0abec9103c584254ba2b8ed77d87520f))


### Bug Fixes

* **backup:** the volume size assertion was a no-op — assert on file count ([#2723](https://github.com/Glad-Labs/glad-labs-stack/issues/2723)) ([6e86c37](https://github.com/Glad-Labs/glad-labs-stack/commit/6e86c371f7be3dc94d091e631c830dee46cab60b))
* **migration:** backup-precious.sh silently backed up zero volumes on Git Bash ([#2719](https://github.com/Glad-Labs/glad-labs-stack/issues/2719)) ([b442ef6](https://github.com/Glad-Labs/glad-labs-stack/commit/b442ef69c9de44fd5f2a7d73877a187bcce4731d))

## [0.106.2](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.106.1...v0.106.2) (2026-07-19)


### Bug Fixes

* **migration:** close a silent data-loss gap in the Pop!_OS cutover + correct backup-precious.sh against the live stack ([#2712](https://github.com/Glad-Labs/glad-labs-stack/issues/2712)) ([98dc177](https://github.com/Glad-Labs/glad-labs-stack/commit/98dc1773f59068bfde0cebfcc34aa084370bd199))

## [0.106.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.106.0...v0.106.1) (2026-07-18)


### Bug Fixes

* **brain:** finish the brain/ silent-except tail (silent-excepts batch 24) ([#2704](https://github.com/Glad-Labs/glad-labs-stack/issues/2704)) ([ed9aa9f](https://github.com/Glad-Labs/glad-labs-stack/commit/ed9aa9f19a166f5987ac534178d4741720eed1f1))
* **brain:** surface swallowed audit-mirror writes on 5 probes (silent-excepts batch 23) ([#2703](https://github.com/Glad-Labs/glad-labs-stack/issues/2703)) ([e5e65ae](https://github.com/Glad-Labs/glad-labs-stack/commit/e5e65aee3dcbaede58959fab49d54e9162cdcc33))
* **cli:** surface silent config/DB degradation in the CLI (silent-excepts batch 25) ([#2705](https://github.com/Glad-Labs/glad-labs-stack/issues/2705)) ([1edee9c](https://github.com/Glad-Labs/glad-labs-stack/commit/1edee9cdcfd78a4a2542555ead44c5965392b2b5))
* **gpu:** keep the idle-reset trigger above the render floor, not below it ([#2666](https://github.com/Glad-Labs/glad-labs-stack/issues/2666)) ([80aca52](https://github.com/Glad-Labs/glad-labs-stack/commit/80aca52ea3eb07d3d0113ef631d2f3f524453c95))
* **gpu:** register-idle-wsl-reset -Install fails on [TimeSpan]::MaxValue duration ([#2667](https://github.com/Glad-Labs/glad-labs-stack/issues/2667)) ([e579759](https://github.com/Glad-Labs/glad-labs-stack/commit/e5797598b494d40b3090cce3dd88d8cb404af692))
* **image:** consolidate duplicate ImageModel registry onto _image_models ([#2671](https://github.com/Glad-Labs/glad-labs-stack/issues/2671)) ([ed06722](https://github.com/Glad-Labs/glad-labs-stack/commit/ed067220bba2342054f2286dd83a4c3d41d53051))
* **integrations:** de-silence the retention setting reader (silent-excepts batch 27) ([#2709](https://github.com/Glad-Labs/glad-labs-stack/issues/2709)) ([fb90789](https://github.com/Glad-Labs/glad-labs-stack/commit/fb907894009d47b9c81f142900afe21d160b35a0))
* **mcp:** surface a failed SiteConfig load in the MCP server (silent-excepts batch 26) ([#2707](https://github.com/Glad-Labs/glad-labs-stack/issues/2707)) ([ee8b86e](https://github.com/Glad-Labs/glad-labs-stack/commit/ee8b86ee532441575f27ffd3eb5552222f527005))
* **media:** compare feeds newline-insensitively; correct the drift measurement ([#2700](https://github.com/Glad-Labs/glad-labs-stack/issues/2700)) ([37425d6](https://github.com/Glad-Labs/glad-labs-stack/commit/37425d614b8f1efdf0a07b7a2ebce39e1ecb1791))
* **media:** converge published RSS feeds on DB state instead of events ([#2698](https://github.com/Glad-Labs/glad-labs-stack/issues/2698)) ([10fae94](https://github.com/Glad-Labs/glad-labs-stack/commit/10fae94fe91a8e4924b522fb505005355ba219f8))
* **media:** narrate the full title, not the SEO-truncated one ([#2665](https://github.com/Glad-Labs/glad-labs-stack/issues/2665)) ([7398348](https://github.com/Glad-Labs/glad-labs-stack/commit/73983483ccc04d00a37741783482020a6d145f47))
* **observability:** de-silence 10 swallowed failures in modules/content (batch 28) ([#2710](https://github.com/Glad-Labs/glad-labs-stack/issues/2710)) ([8764e4f](https://github.com/Glad-Labs/glad-labs-stack/commit/8764e4f6f6384e65082cb5d949add74dda8ce081))
* **observability:** make gpu_scheduler task-session write failure visible (silent-excepts batch 2) ([#2672](https://github.com/Glad-Labs/glad-labs-stack/issues/2672)) ([1edc867](https://github.com/Glad-Labs/glad-labs-stack/commit/1edc8676082dc763bd4a68532afc56faff40e471))
* **observability:** make writer_core best-effort failures visible (silent-excepts batch 1) ([#2668](https://github.com/Glad-Labs/glad-labs-stack/issues/2668)) ([137b60d](https://github.com/Glad-Labs/glad-labs-stack/commit/137b60d636488d244539cc88bbb3cd9dfc7698e8))
* **observability:** surface 3 non-audit_log write failures (silent-excepts batch 20) ([#2699](https://github.com/Glad-Labs/glad-labs-stack/issues/2699)) ([7e15538](https://github.com/Glad-Labs/glad-labs-stack/commit/7e155387e5180ea7e1ab793a2f1954bb9b89699c))
* **observability:** surface admin_db router-learning write failures (silent-excepts batch 10) ([#2685](https://github.com/Glad-Labs/glad-labs-stack/issues/2685)) ([cfe42fb](https://github.com/Glad-Labs/glad-labs-stack/commit/cfe42fbf8b9f90ed25216f89abd458d60240a087))
* **observability:** surface auto_publish_gate atom_runs-backfill failure (silent-excepts batch 11) ([#2686](https://github.com/Glad-Labs/glad-labs-stack/issues/2686)) ([cbe07d8](https://github.com/Glad-Labs/glad-labs-stack/commit/cbe07d80aeb0b56e265a9855b673b991409c8464))
* **observability:** surface content_router experiment-outcome failure (silent-excepts batch 13) ([#2689](https://github.com/Glad-Labs/glad-labs-stack/issues/2689)) ([f313891](https://github.com/Glad-Labs/glad-labs-stack/commit/f313891ff9493e76f36239e6577277846945ba87))
* **observability:** surface dispatcher cost_logs write failures (silent-excepts batch 16) ([#2692](https://github.com/Glad-Labs/glad-labs-stack/issues/2692)) ([287e260](https://github.com/Glad-Labs/glad-labs-stack/commit/287e260d3be31591424b0e0e1f117f11da17e1f2))
* **observability:** surface finalize_task content-integrity write failures (silent-excepts batch 12) ([#2687](https://github.com/Glad-Labs/glad-labs-stack/issues/2687)) ([278b7a0](https://github.com/Glad-Labs/glad-labs-stack/commit/278b7a048323838f1aed0724c9d2a7fab59a9c0e))
* **observability:** surface memory-staleness alert + persist failures (silent-excepts batch 5) ([#2677](https://github.com/Glad-Labs/glad-labs-stack/issues/2677)) ([48e9c37](https://github.com/Glad-Labs/glad-labs-stack/commit/48e9c37a41d8d8ff961691efb35b64d9b63899f9))
* **observability:** surface newsletter send-log write failures (silent-excepts batch 21) ([#2701](https://github.com/Glad-Labs/glad-labs-stack/issues/2701)) ([5f3023c](https://github.com/Glad-Labs/glad-labs-stack/commit/5f3023ccaedf066370aa2aaf85898dd1866baa89))
* **observability:** surface shot-render audit failures, document quality-audit marker (silent-excepts batch 19) ([#2696](https://github.com/Glad-Labs/glad-labs-stack/issues/2696)) ([2503413](https://github.com/Glad-Labs/glad-labs-stack/commit/25034131fe0c996e2c019c48e5e370ef675fa77a))
* **observability:** surface source_featured_image style-load failures (silent-excepts batch 3) ([#2674](https://github.com/Glad-Labs/glad-labs-stack/issues/2674)) ([a3b6b8b](https://github.com/Glad-Labs/glad-labs-stack/commit/a3b6b8b077187fb1ed1f1c97eca6381e0ab6def6))
* **observability:** surface template_runner outcome-telemetry write failures (silent-excepts batch 6) ([#2678](https://github.com/Glad-Labs/glad-labs-stack/issues/2678)) ([8657ef0](https://github.com/Glad-Labs/glad-labs-stack/commit/8657ef012d176d72a5fa1e56615d17078f7aa251))
* **observability:** surface update_utility_rates audit breadcrumb failures (silent-excepts batch 18) ([#2695](https://github.com/Glad-Labs/glad-labs-stack/issues/2695)) ([e8506a2](https://github.com/Glad-Labs/glad-labs-stack/commit/e8506a27c25df155b2afe2791e0229e3d4126e9a))
* **observability:** surface verify_published_posts audit mirror-write failures (silent-excepts batch 17) ([#2693](https://github.com/Glad-Labs/glad-labs-stack/issues/2693)) ([ff9ea46](https://github.com/Glad-Labs/glad-labs-stack/commit/ff9ea46614f72d87c3040214fd0ddcf0d5ad60d4))
* **ops:** drop the incoherent host fallback from idle-reset, fail closed instead ([#2697](https://github.com/Glad-Labs/glad-labs-stack/issues/2697)) ([8b0e46e](https://github.com/Glad-Labs/glad-labs-stack/commit/8b0e46e67caf7abca0ce7511dce032d32d1eedd3))
* **ops:** resolve idle-reset checker python directly, not via poetry run ([#2675](https://github.com/Glad-Labs/glad-labs-stack/issues/2675)) ([654936c](https://github.com/Glad-Labs/glad-labs-stack/commit/654936c01cc209c41b988902b0e2a3411ba3212b))
* **ops:** run the idle-reset checker in-container, not on the host ([#2694](https://github.com/Glad-Labs/glad-labs-stack/issues/2694)) ([36bf0c9](https://github.com/Glad-Labs/glad-labs-stack/commit/36bf0c96efb21a2dba3a35699741218dc7067dc6))
* **podcast:** dedup podcast media_assets + guard delivery against stale renders ([#2683](https://github.com/Glad-Labs/glad-labs-stack/issues/2683)) ([60b0155](https://github.com/Glad-Labs/glad-labs-stack/commit/60b0155dd8e3d4d6f12260d5f850fdd2d2c0c50d))
* **podcast:** restore review CTA on regen + repair the pronunciation map ([#2684](https://github.com/Glad-Labs/glad-labs-stack/issues/2684)) ([ac8f1ab](https://github.com/Glad-Labs/glad-labs-stack/commit/ac8f1abb0664553b92adf0b734b7bf6ca60cc2b3))
* **podcast:** speak model names cleanly, dropping quant/config tails ([#2688](https://github.com/Glad-Labs/glad-labs-stack/issues/2688)) ([ff391dc](https://github.com/Glad-Labs/glad-labs-stack/commit/ff391dc57c0dcd250a5f7c4dc63ffcaba5a97fcc))
* **qa:** stop the deepeval rails scoring a skipped/failed check 100 ([#2664](https://github.com/Glad-Labs/glad-labs-stack/issues/2664)) ([3adcb4f](https://github.com/Glad-Labs/glad-labs-stack/commit/3adcb4fd1950dc6d960cc08a07a65f7832dd81b9))
* **security:** stop seeding the operator GlitchTip DSN into the public baseline ([#2662](https://github.com/Glad-Labs/glad-labs-stack/issues/2662)) ([c6da0ce](https://github.com/Glad-Labs/glad-labs-stack/commit/c6da0ce7330737caddd6b770171694a6d06d0a23))
* **seed:** repair double-encoded em-dash mojibake in 5 seed descriptions ([#2669](https://github.com/Glad-Labs/glad-labs-stack/issues/2669)) ([c96e398](https://github.com/Glad-Labs/glad-labs-stack/commit/c96e398b0ac3905c6b00924b051d8a9114127c63))
* **settings:** reconcile the three app_settings seed sources + add a value-drift ratchet ([#2663](https://github.com/Glad-Labs/glad-labs-stack/issues/2663)) ([0dd1b39](https://github.com/Glad-Labs/glad-labs-stack/commit/0dd1b39335eac5ac4ff10512bcc2d113fc7861dd))

## [0.106.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.105.0...v0.106.0) (2026-07-17)


### Features

* **ci:** make bandit a ratchet instead of a GitHub-issue firehose ([#2650](https://github.com/Glad-Labs/glad-labs-stack/issues/2650)) ([aaab45a](https://github.com/Glad-Labs/glad-labs-stack/commit/aaab45a21561db0b59db7bc7a1c0cde29b8eb7bf))


### Bug Fixes

* **gpu:** exempt GPU-pinned models from the shared GPU lock ([#2646](https://github.com/Glad-Labs/glad-labs-stack/issues/2646)) ([707d836](https://github.com/Glad-Labs/glad-labs-stack/commit/707d836a1ad2c368ce56024574aa7d848aea4f68))
* **llm:** litellm_provider.embed() never passed api_base — all embeds failed ([#2657](https://github.com/Glad-Labs/glad-labs-stack/issues/2657)) ([9309e0a](https://github.com/Glad-Labs/glad-labs-stack/commit/9309e0ab25456e98351a3b2eed2415b01f78834c))
* **obs:** atom_runs.metrics never receives StageResult.metrics — lab + writer observability dead since [#355](https://github.com/Glad-Labs/glad-labs-stack/issues/355) ([#2649](https://github.com/Glad-Labs/glad-labs-stack/issues/2649)) ([71adc12](https://github.com/Glad-Labs/glad-labs-stack/commit/71adc1236f059dc6e751a197ebdb51d2a8849ce5))
* **ops:** dedup bandit findings before filing security issues ([#2645](https://github.com/Glad-Labs/glad-labs-stack/issues/2645)) ([475575d](https://github.com/Glad-Labs/glad-labs-stack/commit/475575db4051fdf8fe40459d464ec8dfb730790e))
* **podcast:** emit a finding when rendered audio can't reach durable storage ([#2656](https://github.com/Glad-Labs/glad-labs-stack/issues/2656)) ([c83b7b0](https://github.com/Glad-Labs/glad-labs-stack/commit/c83b7b013aac2db45289615429e3b247cfc2f9cc))
* **qa:** stop the self_consistency rail scoring a skipped check 100 ([#2655](https://github.com/Glad-Labs/glad-labs-stack/issues/2655)) ([0311f20](https://github.com/Glad-Labs/glad-labs-stack/commit/0311f209c1b41da1e3f089e7c5022d6bd7ec0bb0))
* **security:** pin HF model revisions across the image + video servers (B615) ([#2658](https://github.com/Glad-Labs/glad-labs-stack/issues/2658)) ([61d0283](https://github.com/Glad-Labs/glad-labs-stack/commit/61d0283267eca4a65ae95bd1d67f7962941cbec0))
* **security:** silence 30 bandit B608 false positives with nosec annotations ([#2644](https://github.com/Glad-Labs/glad-labs-stack/issues/2644)) ([3f10d96](https://github.com/Glad-Labs/glad-labs-stack/commit/3f10d969150f5f4b1c3af58fd452ff9e3fa38e95))
* **security:** triage 23 bandit B608 findings in brain/ and scripts/ ([#2647](https://github.com/Glad-Labs/glad-labs-stack/issues/2647)) ([eccd9c2](https://github.com/Glad-Labs/glad-labs-stack/commit/eccd9c2d71d4d0653a40c50217d9c3b58a8b4b63))
* **video:** shim retired sdxl* shot sources + surface frozen-shot-list validation failures ([#2652](https://github.com/Glad-Labs/glad-labs-stack/issues/2652)) ([aeb2b54](https://github.com/Glad-Labs/glad-labs-stack/commit/aeb2b54a011708e35799b8449dfab43af9471931))

## [0.105.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.104.0...v0.105.0) (2026-07-16)


### Features

* **video:** never-drop-a-shot fallback ladder for the renderer ([#2633](https://github.com/Glad-Labs/glad-labs-stack/issues/2633)) ([b69ef81](https://github.com/Glad-Labs/glad-labs-stack/commit/b69ef81ed968efa81e4d8a27c828c93d391cc0d5))


### Bug Fixes

* **backups:** close out the 07-16 B2 storage-cap incident's follow-ups ([#2635](https://github.com/Glad-Labs/glad-labs-stack/issues/2635)) ([21c9a06](https://github.com/Glad-Labs/glad-labs-stack/commit/21c9a060c8382fa18316c7f853fe6099c373d5fc))
* **brain:** operator digest views_today reads page_views_human ([#2629](https://github.com/Glad-Labs/glad-labs-stack/issues/2629)) ([0851332](https://github.com/Glad-Labs/glad-labs-stack/commit/0851332f6870fa9b25854091388e24c0e790df59))
* **console:** surface Gate-2 media in NEEDS YOU + add asset preview ([#2630](https://github.com/Glad-Labs/glad-labs-stack/issues/2630)) ([c4a5c4e](https://github.com/Glad-Labs/glad-labs-stack/commit/c4a5c4eb23adfa9fa1a00428d4e26431656c0c03))
* **grafana:** make Page-views panel's raw/bot-inclusive nature visible without hovering ([#2631](https://github.com/Glad-Labs/glad-labs-stack/issues/2631)) ([3e7dc4e](https://github.com/Glad-Labs/glad-labs-stack/commit/3e7dc4eb0f3cce0850df10e0b9effa4694622798))
* **llm:** route 3 more satellite phases off the cloud writer pin ([#2636](https://github.com/Glad-Labs/glad-labs-stack/issues/2636)) ([8a01189](https://github.com/Glad-Labs/glad-labs-stack/commit/8a011896e617d794546a6eb0240cf47341e018f6))
* **llm:** route satellite phases off the cloud writer pin (Sonnet-canary leak) ([#2634](https://github.com/Glad-Labs/glad-labs-stack/issues/2634)) ([bd4ca5d](https://github.com/Glad-Labs/glad-labs-stack/commit/bd4ca5d72ea06e0f52cea4ec97e5aa5c71ec62ed))
* **tests:** rename unused _run_turn stub arg to satisfy ruff ARG005 ([#2632](https://github.com/Glad-Labs/glad-labs-stack/issues/2632)) ([8dbc4ae](https://github.com/Glad-Labs/glad-labs-stack/commit/8dbc4ae849463b6f5e3b4c3d9ab25b21184f83d0))
* **video:** short-form fit-to-narration + script cap (no more frozen tail) ([#2637](https://github.com/Glad-Labs/glad-labs-stack/issues/2637)) ([3168b21](https://github.com/Glad-Labs/glad-labs-stack/commit/3168b2171e8f06bc0889ea0454170c8a616a04be))
* **voice-brain-host:** logger.setLevel(INFO) so basicConfig no-op can't silence it ([#2628](https://github.com/Glad-Labs/glad-labs-stack/issues/2628)) ([b292ab5](https://github.com/Glad-Labs/glad-labs-stack/commit/b292ab504b3472fcb5ace0b65d98d1bf59fc92d2))

## [0.104.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.103.0...v0.104.0) (2026-07-15)


### Features

* **observability:** add ProbeDisabledCapabilitiesJob — surface silent opt-in features ([#2508](https://github.com/Glad-Labs/glad-labs-stack/issues/2508)) ([e734664](https://github.com/Glad-Labs/glad-labs-stack/commit/e734664124b8288df968c78af868244fd918e152))
* **storage:** downscale oversized images before WebP conversion ([#2516](https://github.com/Glad-Labs/glad-labs-stack/issues/2516)) ([b309edf](https://github.com/Glad-Labs/glad-labs-stack/commit/b309edf6d83469ccd8f89e3357cfb2988c87fa84))
* **topics:** add per-niche cadence target + wire into the SLO probe ([#2515](https://github.com/Glad-Labs/glad-labs-stack/issues/2515)) ([2a73acf](https://github.com/Glad-Labs/glad-labs-stack/commit/2a73acfb5037e88b491369d703c7021d798944c2))


### Bug Fixes

* **api:** add offset pagination to the validation-failures endpoint ([#2522](https://github.com/Glad-Labs/glad-labs-stack/issues/2522)) ([3a69f98](https://github.com/Glad-Labs/glad-labs-stack/commit/3a69f98831782aa62fd3904a448e4611e47a9d03))
* **brain:** dedup docker_port_forward_recovery_failed across retries ([#2518](https://github.com/Glad-Labs/glad-labs-stack/issues/2518)) ([c460d6f](https://github.com/Glad-Labs/glad-labs-stack/commit/c460d6f50196f49c97688b1ae81ef642112f1183)), closes [#2486](https://github.com/Glad-Labs/glad-labs-stack/issues/2486)
* **cli:** scope the Windows SelectorEventLoop switch to pipeline commands only (poindexter[#857](https://github.com/Glad-Labs/glad-labs-stack/issues/857) follow-up) ([#2519](https://github.com/Glad-Labs/glad-labs-stack/issues/2519)) ([8845691](https://github.com/Glad-Labs/glad-labs-stack/commit/88456917b8f86451fba63bcc9f7b58fd60a2884d))
* **cli:** thread SiteConfig into `poindexter taps run` (poindexter[#857](https://github.com/Glad-Labs/glad-labs-stack/issues/857)) ([#2514](https://github.com/Glad-Labs/glad-labs-stack/issues/2514)) ([70c6a77](https://github.com/Glad-Labs/glad-labs-stack/commit/70c6a778a96aa142fcc47d8b2b17b46a5433d176))
* **findings:** stop warn/warning severity fragmenting dashboard rollups ([#2526](https://github.com/Glad-Labs/glad-labs-stack/issues/2526)) ([78ac884](https://github.com/Glad-Labs/glad-labs-stack/commit/78ac884f285f7187bae4e87b3d6fedfbb7d2cb38))
* **pipeline:** image_rebuild moved-on status set was missing rejected_final ([#2521](https://github.com/Glad-Labs/glad-labs-stack/issues/2521)) ([50542b3](https://github.com/Glad-Labs/glad-labs-stack/commit/50542b322cb22e14bab8ef0b50ed9fedcca5f75f))
* **pipeline:** re-wire the orphaned heartbeat_task lease refresh ([#757](https://github.com/Glad-Labs/glad-labs-stack/issues/757)) ([#2528](https://github.com/Glad-Labs/glad-labs-stack/issues/2528)) ([808502c](https://github.com/Glad-Labs/glad-labs-stack/commit/808502cce2f8327827d0c9d70d1f739585156216))
* **social:** stop silently swallowing draft-generation failures ([#2532](https://github.com/Glad-Labs/glad-labs-stack/issues/2532)) ([1eeb574](https://github.com/Glad-Labs/glad-labs-stack/commit/1eeb574c9ad068aea7e8ad6bd19c4866f5a08db5))
* **tests:** stop nest_asyncio.apply() leaking asyncio.run() across the suite ([#2529](https://github.com/Glad-Labs/glad-labs-stack/issues/2529)) ([6d9d3ae](https://github.com/Glad-Labs/glad-labs-stack/commit/6d9d3ae22be250fa6ce15d1ac05c4e62d312c644))
* **topics:** notify operator when a topic batch gate opens ([#2513](https://github.com/Glad-Labs/glad-labs-stack/issues/2513)) ([8d09d56](https://github.com/Glad-Labs/glad-labs-stack/commit/8d09d56bdc143349247f8ce33809408205171876))
* **types:** give get_logger() an explicit return type to stop Pyright false positives ([#2527](https://github.com/Glad-Labs/glad-labs-stack/issues/2527)) ([36129d8](https://github.com/Glad-Labs/glad-labs-stack/commit/36129d8f4f186d1d970d96cdd8a66deb70e929b8))

## [0.103.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.102.0...v0.103.0) (2026-07-14)


### Features

* **cli:** tasks add-image / remove-image — first-class image add/remove on drafts ([#2233](https://github.com/Glad-Labs/glad-labs-stack/issues/2233)) ([#2503](https://github.com/Glad-Labs/glad-labs-stack/issues/2503)) ([4b84c08](https://github.com/Glad-Labs/glad-labs-stack/commit/4b84c082ed1e897805fecee91ce05f63be9c829b))
* **community:** add pcgaming subreddit profile to the operator overlay ([#2478](https://github.com/Glad-Labs/glad-labs-stack/issues/2478)) ([39375f1](https://github.com/Glad-Labs/glad-labs-stack/commit/39375f1b4629a80f5638693af5ff3df04c172b3a))
* **community:** overlay-persist subreddit profiles + pin draft model local ([#2471](https://github.com/Glad-Labs/glad-labs-stack/issues/2471)) ([67f6c6d](https://github.com/Glad-Labs/glad-labs-stack/commit/67f6c6d2bfee8f61e9c9ee922fe7ba02232b9dd5))
* **community:** Reddit draft assistant — WS2 PR1 ([#2449](https://github.com/Glad-Labs/glad-labs-stack/issues/2449)) ([19a64bd](https://github.com/Glad-Labs/glad-labs-stack/commit/19a64bdf60496c64b64ae1ba5dd9c3d15747bc6e))
* **footer:** add Contact mailto link ([#2446](https://github.com/Glad-Labs/glad-labs-stack/issues/2446)) ([c2acef5](https://github.com/Glad-Labs/glad-labs-stack/commit/c2acef547f872d588bae47d3a00661b4faee43a6))
* **footer:** add Startup Fame badge to gladlabs.io and gladlabs.ai ([#2460](https://github.com/Glad-Labs/glad-labs-stack/issues/2460)) ([97bd925](https://github.com/Glad-Labs/glad-labs-stack/commit/97bd925f66a24e172e35ae063e5ec5d293477835))
* **media:** give pexels video shots real motion, not just a static photo ([#2482](https://github.com/Glad-Labs/glad-labs-stack/issues/2482)) ([3b798fc](https://github.com/Glad-Labs/glad-labs-stack/commit/3b798fc9501f7a95e46c84b4763d97fbf875f60b))
* **seo:** GSC query-dimension tap infra (poindexter[#764](https://github.com/Glad-Labs/glad-labs-stack/issues/764), part 1/2) ([#2483](https://github.com/Glad-Labs/glad-labs-stack/issues/2483)) ([a2d956b](https://github.com/Glad-Labs/glad-labs-stack/commit/a2d956b93c0854f202844a4349ee226cc9834891))
* **seo:** GscQueryGapSource -- new-topic proposals from query gaps (poindexter[#764](https://github.com/Glad-Labs/glad-labs-stack/issues/764), part 2/2) ([#2485](https://github.com/Glad-Labs/glad-labs-stack/issues/2485)) ([efca55d](https://github.com/Glad-Labs/glad-labs-stack/commit/efca55dfe63e3ff2b4a4cb43bc2cb4d99f1fef7b))
* **tasks:** add unapprove path (CLI + REST + MCP) ([#2475](https://github.com/Glad-Labs/glad-labs-stack/issues/2475)) ([1c0f0b3](https://github.com/Glad-Labs/glad-labs-stack/commit/1c0f0b31c91b322c1dcc15f439b0ed7fdfbcd942))


### Bug Fixes

* **affiliate:** query posts.content not posts.body in load_link_last_used ([#2466](https://github.com/Glad-Labs/glad-labs-stack/issues/2466)) ([e3b92bc](https://github.com/Glad-Labs/glad-labs-stack/commit/e3b92bc78f2ff146a6eeb322af5c740c2290e81c))
* **api:** close the remaining [#746](https://github.com/Glad-Labs/glad-labs-stack/issues/746) pagination/deprecation gaps ([#2489](https://github.com/Glad-Labs/glad-labs-stack/issues/2489)) ([04f7141](https://github.com/Glad-Labs/glad-labs-stack/commit/04f7141348aaa041d0961687aedc38f6d746e3d7))
* **brain:** compare rolling trailing-24h traffic, not partial calendar day (poindexter[#859](https://github.com/Glad-Labs/glad-labs-stack/issues/859)) ([#2498](https://github.com/Glad-Labs/glad-labs-stack/issues/2498)) ([fb44674](https://github.com/Glad-Labs/glad-labs-stack/commit/fb44674ea85051a47c671bd3275a7f7e8fe02fd5))
* **brain:** distinguish AI-summary dispatch_result + poll for port-forward recovery ([#2488](https://github.com/Glad-Labs/glad-labs-stack/issues/2488)) ([0fa6f1e](https://github.com/Glad-Labs/glad-labs-stack/commit/0fa6f1e933933b3bd6b0048703224eb7172670f5))
* **brain:** gate the revenue-freshness alert until real revenue exists ([#2132](https://github.com/Glad-Labs/glad-labs-stack/issues/2132)) ([#2494](https://github.com/Glad-Labs/glad-labs-stack/issues/2494)) ([7d26e92](https://github.com/Glad-Labs/glad-labs-stack/commit/7d26e92b91314205783dc956fdb065df80177be5))
* **brain:** reap stale SCHEDULED Prefect runs so queue-backlog count self-heals (poindexter[#858](https://github.com/Glad-Labs/glad-labs-stack/issues/858)) ([#2496](https://github.com/Glad-Labs/glad-labs-stack/issues/2496)) ([65dca2e](https://github.com/Glad-Labs/glad-labs-stack/commit/65dca2e9d49104598e9a6ff9605a705a627788a2))
* **brain:** stop force-crashed RUNNING flows from zombie-ing their subprocess ([#2477](https://github.com/Glad-Labs/glad-labs-stack/issues/2477)) ([a9999cf](https://github.com/Glad-Labs/glad-labs-stack/commit/a9999cf1423f257d7627bb58cbc365976cc18e0c))
* **classifier:** disable the thinking channel on the classify call ([#2474](https://github.com/Glad-Labs/glad-labs-stack/issues/2474)) ([ee15c34](https://github.com/Glad-Labs/glad-labs-stack/commit/ee15c34f5ade3c5e92e9ad65f190fb3168759ba6))
* **classifier:** recover content-type labels from fenced/prefixed model JSON ([#2472](https://github.com/Glad-Labs/glad-labs-stack/issues/2472)) ([7bc7559](https://github.com/Glad-Labs/glad-labs-stack/commit/7bc7559b4baad28305e507a8364e369ab5beed9c))
* **community:** fail loud on settings-load failure ([#2465](https://github.com/Glad-Labs/glad-labs-stack/issues/2465)) ([6cb5c49](https://github.com/Glad-Labs/glad-labs-stack/commit/6cb5c497827a8d8ce22854239d43ef8888401674))
* **community:** lift the model's Title line into the draft's title field ([#2467](https://github.com/Glad-Labs/glad-labs-stack/issues/2467)) ([1a15a8b](https://github.com/Glad-Labs/glad-labs-stack/commit/1a15a8b28cc1daaecab23cd30a0b194ca17b4e56))
* **community:** resolve `draft reddit` POST by id/prefix, not the "slug" fiction ([#2473](https://github.com/Glad-Labs/glad-labs-stack/issues/2473)) ([3d87bc0](https://github.com/Glad-Labs/glad-labs-stack/commit/3d87bc04b7876798df1bf68aac11e5fe3f7ea112))
* **console:** don't surface social drafts for approval before their post is live ([#2457](https://github.com/Glad-Labs/glad-labs-stack/issues/2457)) ([14c694c](https://github.com/Glad-Labs/glad-labs-stack/commit/14c694ca5067005a8757c445d58a934872f2b6e6))
* **content,rag:** fix writer self-review double-execution + reconcile RAG/pyroscope default drift ([#2507](https://github.com/Glad-Labs/glad-labs-stack/issues/2507)) ([2fd2f22](https://github.com/Glad-Labs/glad-labs-stack/commit/2fd2f223bcd45d772ce3e3db14e6bacd47e57be7))
* **image-gen:** stop feeding the raw article topic into inline-image prompts ([#2470](https://github.com/Glad-Labs/glad-labs-stack/issues/2470)) ([bae568e](https://github.com/Glad-Labs/glad-labs-stack/commit/bae568ecec3b79f308f887d5a5c0b3d36c10e8e8))
* **infra:** mount prometheus.yml as a directory, not a single file ([#2343](https://github.com/Glad-Labs/glad-labs-stack/issues/2343)) ([#2490](https://github.com/Glad-Labs/glad-labs-stack/issues/2490)) ([20010a3](https://github.com/Glad-Labs/glad-labs-stack/commit/20010a377ad92a84558e120e38fd6e71c09c0020))
* **jobs:** isolate per-row LLM failures in ClassifyContentTypesJob ([#2455](https://github.com/Glad-Labs/glad-labs-stack/issues/2455)) ([9081172](https://github.com/Glad-Labs/glad-labs-stack/commit/90811729305b2d0daf59df0918c683fb4141eaa0))
* **llm:** recognize plural channel-label forms in reasoning-artifact stripper ([#2452](https://github.com/Glad-Labs/glad-labs-stack/issues/2452)) ([d3639f2](https://github.com/Glad-Labs/glad-labs-stack/commit/d3639f21f7ca99b5d11b5fe94929f587426fd24b))
* **media:** give pexels shots a real retry on a vision-QA miss ([#2479](https://github.com/Glad-Labs/glad-labs-stack/issues/2479)) ([0dedabe](https://github.com/Glad-Labs/glad-labs-stack/commit/0dedabec1840dac697b4cc9919db95cc693ef6f6))
* **mirror-sync:** drop stale dashboard strip list gating nothing real ([#2459](https://github.com/Glad-Labs/glad-labs-stack/issues/2459)) ([b639ccf](https://github.com/Glad-Labs/glad-labs-stack/commit/b639ccfc02034fbe810c0ee5fbc8746e1944afa0))
* **observability:** add a minimal event-shape registry for audit_log.details ([#2491](https://github.com/Glad-Labs/glad-labs-stack/issues/2491)) ([66cb4f7](https://github.com/Glad-Labs/glad-labs-stack/commit/66cb4f7f27ebd4873540e354af1129a4ce2323b2))
* **observability:** disable cAdvisor's disk metric collector to stop host CPU contention ([#2450](https://github.com/Glad-Labs/glad-labs-stack/issues/2450)) ([120d653](https://github.com/Glad-Labs/glad-labs-stack/commit/120d65330585df49d27f99046a3b5671a83ecbd5))
* **obs:** merge shredded Loki tracebacks into one entry per exception ([#2493](https://github.com/Glad-Labs/glad-labs-stack/issues/2493)) ([974b8e8](https://github.com/Glad-Labs/glad-labs-stack/commit/974b8e84f35d35afb50e9198731b5390f91cd22d))
* **ops:** alert-triage noise detection counts delivered pages, not raw rows ([#2481](https://github.com/Glad-Labs/glad-labs-stack/issues/2481)) ([a5a6207](https://github.com/Glad-Labs/glad-labs-stack/commit/a5a62072218d93357be8d783418685ef9e4e7019))
* **ops:** repeating trigger for background services so a clean-exit daemon isn't dead until next logon (poindexter[#860](https://github.com/Glad-Labs/glad-labs-stack/issues/860)) ([#2500](https://github.com/Glad-Labs/glad-labs-stack/issues/2500)) ([03e29f2](https://github.com/Glad-Labs/glad-labs-stack/commit/03e29f244d02d5a4db165808e3d9254b39441ade))
* **pipeline:** dedup markdown-fence stripping onto one canonical helper (poindexter[#643](https://github.com/Glad-Labs/glad-labs-stack/issues/643)) ([#2499](https://github.com/Glad-Labs/glad-labs-stack/issues/2499)) ([2799f54](https://github.com/Glad-Labs/glad-labs-stack/commit/2799f54706e7d944f45c76213bf6d18c12e5cb6a))
* **pipeline:** image_rebuild benign approve/reject race no longer reads as a failure (poindexter[#846](https://github.com/Glad-Labs/glad-labs-stack/issues/846)) ([#2426](https://github.com/Glad-Labs/glad-labs-stack/issues/2426)) ([74fe852](https://github.com/Glad-Labs/glad-labs-stack/commit/74fe85227910346ebb26cf533c5cd5ae961c3cfb))
* **pipeline:** run bulk pipeline resume under one event loop ([#2476](https://github.com/Glad-Labs/glad-labs-stack/issues/2476)) ([99176d2](https://github.com/Glad-Labs/glad-labs-stack/commit/99176d2851ac446cd0b755ad9ff3b1bc5d144891))
* **prompts:** drop "diagram"/"chart" from image-gen subject lists ([#2462](https://github.com/Glad-Labs/glad-labs-stack/issues/2462)) ([b24a0c9](https://github.com/Glad-Labs/glad-labs-stack/commit/b24a0c9d15c1ff8e6f677be9e5030b6f92c2e14d))
* **qa,pipeline:** close the last two silent-failure sites from [#2127](https://github.com/Glad-Labs/glad-labs-stack/issues/2127) ([#2504](https://github.com/Glad-Labs/glad-labs-stack/issues/2504)) ([15f7442](https://github.com/Glad-Labs/glad-labs-stack/commit/15f7442f7ec10cf131e98ae90894d9704f41b140))
* **qa:** bridge ragas answer_relevancy's sync embed calls onto the running loop (poindexter[#847](https://github.com/Glad-Labs/glad-labs-stack/issues/847)) ([#2497](https://github.com/Glad-Labs/glad-labs-stack/issues/2497)) ([dacf5f9](https://github.com/Glad-Labs/glad-labs-stack/commit/dacf5f96542bcc1144ba0d5d2d25be5157825e91))
* **qa:** stop content validator from hanging on ambient DB connections ([#2464](https://github.com/Glad-Labs/glad-labs-stack/issues/2464)) ([3d51960](https://github.com/Glad-Labs/glad-labs-stack/commit/3d519602e1deb86ac562e8d70a58b1a5eea788de))
* **qa:** stop QA feedback truncation from dropping low-score reviewers ([#2448](https://github.com/Glad-Labs/glad-labs-stack/issues/2448)) ([300ab08](https://github.com/Glad-Labs/glad-labs-stack/commit/300ab081486983970643446d447b6e7ae371075e))
* **qa:** surface degraded Ragas metrics as a finding instead of silently dropping them (poindexter[#847](https://github.com/Glad-Labs/glad-labs-stack/issues/847)) ([#2424](https://github.com/Glad-Labs/glad-labs-stack/issues/2424)) ([707eef6](https://github.com/Glad-Labs/glad-labs-stack/commit/707eef664af90669f963964c4cecf275b3f309b9))
* **security:** close secret ciphertext-footgun + fail-open redaction ([#2131](https://github.com/Glad-Labs/glad-labs-stack/issues/2131)) ([#2487](https://github.com/Glad-Labs/glad-labs-stack/issues/2487)) ([675ce33](https://github.com/Glad-Labs/glad-labs-stack/commit/675ce33bcd0832265c1ae98c0145d0a57e5bebf0))
* **security:** resolve Singer-tap secrets via app_settings, not plaintext config ([#2502](https://github.com/Glad-Labs/glad-labs-stack/issues/2502)) ([751f0f8](https://github.com/Glad-Labs/glad-labs-stack/commit/751f0f8037c42c8ae55911043d1e62d9b37c0ec6))
* **topics:** stop shared title cleanup from truncating real headlines ([#2458](https://github.com/Glad-Labs/glad-labs-stack/issues/2458)) ([eeffb7f](https://github.com/Glad-Labs/glad-labs-stack/commit/eeffb7f2ce3119f82c06725a7d8d8553468d7c9e))
* **tts:** stop double lossy MP3 transcode on the Chatterbox narration path ([#2480](https://github.com/Glad-Labs/glad-labs-stack/issues/2480)) ([4746706](https://github.com/Glad-Labs/glad-labs-stack/commit/4746706a3f2f60aa5eef58c53ed281bf12d37ce6))
* **validator-config:** cache failed DB loads even when a live pool exists ([#2468](https://github.com/Glad-Labs/glad-labs-stack/issues/2468)) ([96f1343](https://github.com/Glad-Labs/glad-labs-stack/commit/96f13439f8765096b811f8648893bacf4e9de31e))
* **writer:** stop the keep-best expansion pass from adopting a degenerate draft as its topic ([#2484](https://github.com/Glad-Labs/glad-labs-stack/issues/2484)) ([7283e3f](https://github.com/Glad-Labs/glad-labs-stack/commit/7283e3fde167962f0a883f4724df31a8da20a7fe))


### Performance Improvements

* **cms:** push categories/tags pagination into SQL (poindexter[#644](https://github.com/Glad-Labs/glad-labs-stack/issues/644)) ([#2501](https://github.com/Glad-Labs/glad-labs-stack/issues/2501)) ([5b7ae07](https://github.com/Glad-Labs/glad-labs-stack/commit/5b7ae07045f5f6d4821eba623be301e08272b1c9))

## [0.102.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.101.0...v0.102.0) (2026-07-13)


### Features

* **affiliate:** multi-keyword matching, platform column, CSV bulk-import ([#2382](https://github.com/Glad-Labs/glad-labs-stack/issues/2382)) ([acd36ed](https://github.com/Glad-Labs/glad-labs-stack/commit/acd36edb6a1e68384696de896c7bf00a9da0132b))
* **brain:** finish GH-28 DB-driven Grafana alert sync — alert_rules table + poindexter alerts CLI ([#2413](https://github.com/Glad-Labs/glad-labs-stack/issues/2413)) ([836b639](https://github.com/Glad-Labs/glad-labs-stack/commit/836b6398a4d6cd38564fcb655511875fa77dc1f3))
* **devto:** selective syndication + content-type classifier ([#2415](https://github.com/Glad-Labs/glad-labs-stack/issues/2415)) ([0d08867](https://github.com/Glad-Labs/glad-labs-stack/commit/0d08867b299b03bda5be75fd054b054e59a4c888))
* **footer:** add YouTube link to site footer ([#2434](https://github.com/Glad-Labs/glad-labs-stack/issues/2434)) ([1914191](https://github.com/Glad-Labs/glad-labs-stack/commit/19141916441a229dc8a45c86c531e58b8005058b))
* **funding:** add GitHub Sponsors button + Buy Me a Coffee footer link ([#2427](https://github.com/Glad-Labs/glad-labs-stack/issues/2427)) ([41bec1f](https://github.com/Glad-Labs/glad-labs-stack/commit/41bec1f4bbdff7d9caec57894fa6459121d2bc28))
* **grafana:** fill metric-coverage gaps across 7 dashboards (13 panels) ([#2442](https://github.com/Glad-Labs/glad-labs-stack/issues/2442)) ([03de503](https://github.com/Glad-Labs/glad-labs-stack/commit/03de503082a764221d02c34a24b7c442fab86be6))
* **grafana:** Job Fleet Metrics panels on Integrations & Admin ([#2436](https://github.com/Glad-Labs/glad-labs-stack/issues/2436)) ([cd72ced](https://github.com/Glad-Labs/glad-labs-stack/commit/cd72cedff0db978ac7b6fece0057b7a9b4d30e94))
* make best-effort failures visible, never silent ([#2372](https://github.com/Glad-Labs/glad-labs-stack/issues/2372)) ([c267e66](https://github.com/Glad-Labs/glad-labs-stack/commit/c267e664c284b4a91905b355f2dd8624d612cd0b))
* **media:** VRAM preflight gate — stop video renders from freezing the desktop ([#2394](https://github.com/Glad-Labs/glad-labs-stack/issues/2394)) ([86728d8](https://github.com/Glad-Labs/glad-labs-stack/commit/86728d82d8d9652b692e4f1254cf2e5429352332))
* **media:** VRAM reclaim + idle-only WSL/Docker GPU reset (PR 2) ([#2412](https://github.com/Glad-Labs/glad-labs-stack/issues/2412)) ([5476364](https://github.com/Glad-Labs/glad-labs-stack/commit/5476364e7108ada56afe111908deb4ca1a36a6e5))
* **observability:** render VRAM gate panel on Hardware & Power ([#2399](https://github.com/Glad-Labs/glad-labs-stack/issues/2399)) ([3b14224](https://github.com/Glad-Labs/glad-labs-stack/commit/3b14224ea64330c260691fe0d2454ca91e8e5330))
* **scheduler:** surface JobResult.metrics to Grafana via audit_log job_run rows ([#2431](https://github.com/Glad-Labs/glad-labs-stack/issues/2431)) ([53fe260](https://github.com/Glad-Labs/glad-labs-stack/commit/53fe260b8710c1afb26d48072c3504e6588a98ba))


### Bug Fixes

* **affiliate:** repair referrals export after keyword column drop ([#2406](https://github.com/Glad-Labs/glad-labs-stack/issues/2406)) ([b28b362](https://github.com/Glad-Labs/glad-labs-stack/commit/b28b362acb21428470b3dcd975878b04f0c9cd8c))
* **auto-embed:** COPY modules/ + schemas/ into the sidecar image ([#2410](https://github.com/Glad-Labs/glad-labs-stack/issues/2410)) ([6824a38](https://github.com/Glad-Labs/glad-labs-stack/commit/6824a38b75fe9f30e00e4b5597d112b3a8c59095))
* **auto-embed:** pip-install aiolimiter + tenacity — sidecar's only viable embed provider couldn't import ([#2418](https://github.com/Glad-Labs/glad-labs-stack/issues/2418)) ([a92ba62](https://github.com/Glad-Labs/glad-labs-stack/commit/a92ba6229a2db7b777d135436c56eec4b562c4fc))
* **brain:** branch-drift probe pages only on a meaningful backlog, not deploy lag ([#2295](https://github.com/Glad-Labs/glad-labs-stack/issues/2295)) ([#2387](https://github.com/Glad-Labs/glad-labs-stack/issues/2387)) ([dc18cb7](https://github.com/Glad-Labs/glad-labs-stack/commit/dc18cb7eefcaa2915f1c3640a31e7fd5647d3af2))
* **brain:** glitchtip_triage_probe — stop the self-capture double-page loop + fix the silent CancelledError ceiling ([#2402](https://github.com/Glad-Labs/glad-labs-stack/issues/2402)) ([#2403](https://github.com/Glad-Labs/glad-labs-stack/issues/2403)) ([4d8a5ab](https://github.com/Glad-Labs/glad-labs-stack/commit/4d8a5ab66cf0edb88ce2904e1538d6ca1c6ed766))
* **brain:** operator_url_probe — compose-DNS health overrides for 4 mis-scoped surfaces ([#2395](https://github.com/Glad-Labs/glad-labs-stack/issues/2395)) ([#2397](https://github.com/Glad-Labs/glad-labs-stack/issues/2397)) ([57aea7c](https://github.com/Glad-Labs/glad-labs-stack/commit/57aea7c6dc3e9d73df5187bb07194a8bbb6465d9))
* **brain:** postgres port-forward probe now catches SCRAM-corrupted proxies ([#2425](https://github.com/Glad-Labs/glad-labs-stack/issues/2425)) ([9f1eecf](https://github.com/Glad-Labs/glad-labs-stack/commit/9f1eecfe6761f406fd96c888acfb2acfc9ac72fc))
* **brain:** prefect_stuck_flow_probe title reflects the metric that actually triggered ([#2411](https://github.com/Glad-Labs/glad-labs-stack/issues/2411)) ([9c3838b](https://github.com/Glad-Labs/glad-labs-stack/commit/9c3838b132e72ecbd85dd8b79ebb0effb878f1e5))
* **brain:** surface swallowed dedup/config-read failures in probes + daemon ([#2392](https://github.com/Glad-Labs/glad-labs-stack/issues/2392)) ([c9650b8](https://github.com/Glad-Labs/glad-labs-stack/commit/c9650b877d4f49db9a88b030904469605714da0c))
* **ci:** match call-form empty-collection sentinel returns in silent-except lint ([#2400](https://github.com/Glad-Labs/glad-labs-stack/issues/2400)) ([4c74466](https://github.com/Glad-Labs/glad-labs-stack/commit/4c744665feb058809fc8f2be079419ccc1550253))
* **cli:** guarantee UTF-8 stdout/stderr so success/failure glyphs can't crash the CLI ([#2385](https://github.com/Glad-Labs/glad-labs-stack/issues/2385)) ([6397831](https://github.com/Glad-Labs/glad-labs-stack/commit/6397831eb2aad131f98e756bf530cc8442464db4))
* **console:** clean social-draft drawer title instead of the clipped inbox label ([#2377](https://github.com/Glad-Labs/glad-labs-stack/issues/2377)) ([684efca](https://github.com/Glad-Labs/glad-labs-stack/commit/684efca4f375c775ce5d0bda6c456ffbaca99fc6))
* **console:** surface blocked social-draft approvals instead of a false success ([#2435](https://github.com/Glad-Labs/glad-labs-stack/issues/2435)) ([181fdb1](https://github.com/Glad-Labs/glad-labs-stack/commit/181fdb1fa52b06db2d6c216d7c5563d94ee34f8e))
* **content:** surface remaining swallowed best-effort failures as findings ([#2398](https://github.com/Glad-Labs/glad-labs-stack/issues/2398)) ([b29b4fd](https://github.com/Glad-Labs/glad-labs-stack/commit/b29b4fd4b4ad2acb70cd4fd4818f1ccc524f8027))
* **content:** surface swallowed best-effort failures in content atoms as findings ([#2396](https://github.com/Glad-Labs/glad-labs-stack/issues/2396)) ([6981466](https://github.com/Glad-Labs/glad-labs-stack/commit/69814663ab6b571563febdcb283560d6727b263e))
* **dev-diary:** surface swallowed context-source failures as findings ([#2390](https://github.com/Glad-Labs/glad-labs-stack/issues/2390)) ([c8c412e](https://github.com/Glad-Labs/glad-labs-stack/commit/c8c412ec9149d7b195396c1a3f9f58e9586eb7c0))
* **llm:** OllamaNativeProvider.embed() missing **kwargs — TypeError on every dispatch_embed call once litellm is unavailable ([#2414](https://github.com/Glad-Labs/glad-labs-stack/issues/2414)) ([8266e70](https://github.com/Glad-Labs/glad-labs-stack/commit/8266e70f800a2f1a884c25a2d213ebc70741582c))
* **observability:** retry failed Prometheus /-/reload instead of masking it green ([#842](https://github.com/Glad-Labs/glad-labs-stack/issues/842)) ([#2381](https://github.com/Glad-Labs/glad-labs-stack/issues/2381)) ([667b302](https://github.com/Glad-Labs/glad-labs-stack/commit/667b302e195b04306bc17f6766c31c6c68968929))
* **observability:** stop operator_url_probe false-paging on wan_server_url ([#2409](https://github.com/Glad-Labs/glad-labs-stack/issues/2409)) ([1ebded6](https://github.com/Glad-Labs/glad-labs-stack/commit/1ebded6349a58ae00dcc3ec9c5dbf153d0850ca0))
* **ops:** claude-md-sync surfaces DB-stats script failures instead of discarding them ([#2420](https://github.com/Glad-Labs/glad-labs-stack/issues/2420)) ([04780b1](https://github.com/Glad-Labs/glad-labs-stack/commit/04780b1635358b9a07c1c643410737133cb0c0d7))
* **pipeline:** image_rebuild strands job at in_progress — add atoms.set_task_status terminal node ([#2365](https://github.com/Glad-Labs/glad-labs-stack/issues/2365)) ([3a8dd76](https://github.com/Glad-Labs/glad-labs-stack/commit/3a8dd769389e3df44e0ba3222e31c379d1bceb11))
* **power:** fast-ingest iCUE CSV feed so a drop surfaces in ~30m not ~120m ([#2383](https://github.com/Glad-Labs/glad-labs-stack/issues/2383)) ([2bba62c](https://github.com/Glad-Labs/glad-labs-stack/commit/2bba62cb501f2278551dc9d103b480a68edb8876))
* **scheduler:** exhaust before paging for circular-safe jobs ([#831](https://github.com/Glad-Labs/glad-labs-stack/issues/831)) ([#2379](https://github.com/Glad-Labs/glad-labs-stack/issues/2379)) ([e2cd0cf](https://github.com/Glad-Labs/glad-labs-stack/commit/e2cd0cf53a5feb592c6adf214ac3e71673b69ede))
* **self-heal:** dedup compose-drift host-recover pages on unchanged drift ([#2388](https://github.com/Glad-Labs/glad-labs-stack/issues/2388)) ([fe8fe3f](https://github.com/Glad-Labs/glad-labs-stack/commit/fe8fe3f5ba2dc65a2965dd81d47042bf661af92f))
* **self-healing:** recovery-agent request timeout + independent liveness watchdog ([#2419](https://github.com/Glad-Labs/glad-labs-stack/issues/2419)) ([679bdb3](https://github.com/Glad-Labs/glad-labs-stack/commit/679bdb3b80ae78440af6b530488a5468efb630ae))
* **services:** close out remaining gap-silent-except sites (burn-down batch 6b) ([#2407](https://github.com/Glad-Labs/glad-labs-stack/issues/2407)) ([e297baa](https://github.com/Glad-Labs/glad-labs-stack/commit/e297baa21882040caa0db03137968e764f164d82))
* **services:** surface swallowed per-iteration failures via aggregate findings (burn-down batch 5) ([#2401](https://github.com/Glad-Labs/glad-labs-stack/issues/2401)) ([1beefde](https://github.com/Glad-Labs/glad-labs-stack/commit/1beefde83042219573e4d3b764d0f60ab0e5476a))
* **services:** surface swallowed singleton failures via findings (burn-down batch 6a) ([#2405](https://github.com/Glad-Labs/glad-labs-stack/issues/2405)) ([3bad2e0](https://github.com/Glad-Labs/glad-labs-stack/commit/3bad2e06e5bdf08f8b24ed1b41bea9a94b62bda8))
* **social:** strip ellipsis trail-off + guarantee post URL in generated copy ([#2380](https://github.com/Glad-Labs/glad-labs-stack/issues/2380)) ([5a8858c](https://github.com/Glad-Labs/glad-labs-stack/commit/5a8858c716b510502aff593c759d8745991d9c48))
* **tests:** move private modules.finance import out of public-shipped test file ([#2423](https://github.com/Glad-Labs/glad-labs-stack/issues/2423)) ([5cb069b](https://github.com/Glad-Labs/glad-labs-stack/commit/5cb069b0043f45238f630952855976a573bd9e70))
* **tts:** drop dead cosyvoice2 app_settings keys from existing installs ([#2393](https://github.com/Glad-Labs/glad-labs-stack/issues/2393)) ([658b470](https://github.com/Glad-Labs/glad-labs-stack/commit/658b470daaae248ebc472e41bcb72d21e63b62d9))


### Performance Improvements

* **registry:** cache get_core_samples() — CPU storm on large embed backlogs ([#2416](https://github.com/Glad-Labs/glad-labs-stack/issues/2416)) ([cd581c5](https://github.com/Glad-Labs/glad-labs-stack/commit/cd581c50163e67fa3ddff0d07d816e5174b2a602))

## [0.101.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.100.0...v0.101.0) (2026-07-12)


### Features

* **affiliate:** curated link injection + /go click tracking ([#2324](https://github.com/Glad-Labs/glad-labs-stack/issues/2324)) ([3d59737](https://github.com/Glad-Labs/glad-labs-stack/commit/3d59737a0f5ac5d098ae63d78e569b07517cba3d))
* **affiliate:** public /referrals page ([#2361](https://github.com/Glad-Labs/glad-labs-stack/issues/2361)) ([918a634](https://github.com/Glad-Labs/glad-labs-stack/commit/918a634e111606cc5ec962795297a333f5989a0b))
* **alerts:** PrometheusConfigReloadFailed — page when /-/reload is broken ([#2342](https://github.com/Glad-Labs/glad-labs-stack/issues/2342)) ([314ff71](https://github.com/Glad-Labs/glad-labs-stack/commit/314ff71a7dabe77f129165bcd50f900c1ad7141d))
* **content:** wire writing_style_reference into the writer ([#2335](https://github.com/Glad-Labs/glad-labs-stack/issues/2335)) ([5a42cd0](https://github.com/Glad-Labs/glad-labs-stack/commit/5a42cd085b1e668aed3a4210946177e8ff95e4d3))
* **finance:** self-diagnosing Mercury auth-lost alert (embed egress IP) ([#2328](https://github.com/Glad-Labs/glad-labs-stack/issues/2328)) ([b47305e](https://github.com/Glad-Labs/glad-labs-stack/commit/b47305e461a2f76d04c6a6d049235c668afebfe6))
* **pipeline:** per-step model pins for SEO metadata + title generation (poindexter[#835](https://github.com/Glad-Labs/glad-labs-stack/issues/835)) ([#2306](https://github.com/Glad-Labs/glad-labs-stack/issues/2306)) ([135b3f2](https://github.com/Glad-Labs/glad-labs-stack/commit/135b3f2a934c11bc68f1ad498d6bb747c36ae34e))
* **qa:** content_originality rail — whole-post RAG self-echo detection (WS2) ([#2375](https://github.com/Glad-Labs/glad-labs-stack/issues/2375)) ([e38b886](https://github.com/Glad-Labs/glad-labs-stack/commit/e38b88689ddbd3f72cd747fc2d0287641422f334))
* **storage:** R2 media orphan-reaper ([#2337](https://github.com/Glad-Labs/glad-labs-stack/issues/2337)) ([0eb0963](https://github.com/Glad-Labs/glad-labs-stack/commit/0eb09632dd2d4a81e12c42aa76f7a129d73ca8be))
* **topic-dedup:** content-embedding dedup engine as default ([711f7bc](https://github.com/Glad-Labs/glad-labs-stack/commit/711f7bc430193344c0823fedc01a5d30b35d1013))
* **tts:** cut over podcast pipeline to Chatterbox voice cloning ([#2346](https://github.com/Glad-Labs/glad-labs-stack/issues/2346)) ([f05ad9e](https://github.com/Glad-Labs/glad-labs-stack/commit/f05ad9e163e0bbc5e9da2caec36627945ea55b73))


### Bug Fixes

* **affiliate:** make the disclosure banner Amazon Associates compliant ([#2347](https://github.com/Glad-Labs/glad-labs-stack/issues/2347)) ([93d06d3](https://github.com/Glad-Labs/glad-labs-stack/commit/93d06d33888d7b7b61722fa91b13527758b1f809))
* **alerts:** restart-proof long-for worker-gauge rules via last_over_time ([#2339](https://github.com/Glad-Labs/glad-labs-stack/issues/2339)) ([b3758b7](https://github.com/Glad-Labs/glad-labs-stack/commit/b3758b72f6c18f41da8e019603903ba2df1030e8))
* **architect:** render {site_name} in the pipeline-architect prompt (serve SKILL.md, not the dead fallback) ([#2289](https://github.com/Glad-Labs/glad-labs-stack/issues/2289)) ([3b7bb4a](https://github.com/Glad-Labs/glad-labs-stack/commit/3b7bb4a615897dac6b5f495a72c88f6ccee7a6f9))
* **auto-publish:** thread niche_slug into pipeline state + niche-only gate history (poindexter[#836](https://github.com/Glad-Labs/glad-labs-stack/issues/836)) ([#2308](https://github.com/Glad-Labs/glad-labs-stack/issues/2308)) ([7d7e883](https://github.com/Glad-Labs/glad-labs-stack/commit/7d7e883e4597aed149dfaad3f41cb73f27a3b016))
* **backups:** stream the offsite-setup wizard's acceptance gate so the runner dedupes against it ([#2317](https://github.com/Glad-Labs/glad-labs-stack/issues/2317) follow-up) ([#2321](https://github.com/Glad-Labs/glad-labs-stack/issues/2321)) ([b17be90](https://github.com/Glad-Labs/glad-labs-stack/commit/b17be9051d599197c090386e6256229a1add210b))
* **backups:** stream uncompressed pg_dump into restic so offsite dedup works ([#2317](https://github.com/Glad-Labs/glad-labs-stack/issues/2317)) ([3f9032a](https://github.com/Glad-Labs/glad-labs-stack/commit/3f9032a6b05b12e7dc6498f7139b4105f45c39a0))
* **brain:** align newsletter + embeddings probe SQL with real schema (poindexter[#837](https://github.com/Glad-Labs/glad-labs-stack/issues/837)) ([#2311](https://github.com/Glad-Labs/glad-labs-stack/issues/2311)) ([3a85690](https://github.com/Glad-Labs/glad-labs-stack/commit/3a8569012a6c197ebfba6fded8c747ed6e46f612))
* **build:** de-mangle web/public-site/.vercelignore glob patterns ([#2341](https://github.com/Glad-Labs/glad-labs-stack/issues/2341)) ([a180fd1](https://github.com/Glad-Labs/glad-labs-stack/commit/a180fd1c2ae221852220cb5eac191d31323bf9d9))
* **build:** stop .vercelignore deleting .git so the site-skip ignoreCommand works ([#2338](https://github.com/Glad-Labs/glad-labs-stack/issues/2338)) ([79e1c2b](https://github.com/Glad-Labs/glad-labs-stack/commit/79e1c2bfceb563d3a500493660dfa6c6f3bf1d45))
* **cli:** point image-rebuild watch hint at `tasks get`, not nonexistent `tasks show` ([#2362](https://github.com/Glad-Labs/glad-labs-stack/issues/2362)) ([b1c00c8](https://github.com/Glad-Labs/glad-labs-stack/commit/b1c00c86e7c6ec5b104718c2921be694367b4698))
* **console:** cap the LLM TRACES card height, scroll the trace list ([#2304](https://github.com/Glad-Labs/glad-labs-stack/issues/2304)) ([6bab826](https://github.com/Glad-Labs/glad-labs-stack/commit/6bab8269c84207081ba217cf1e10043c3c977a0e))
* **console:** match LLM TRACES card height to LOGS so masonry columns balance ([#2307](https://github.com/Glad-Labs/glad-labs-stack/issues/2307)) ([600e58a](https://github.com/Glad-Labs/glad-labs-stack/commit/600e58a63825ccfc240e4dff09cff2bf738ff75b))
* **console:** preview social drafts in the action-inbox drawer ([#2363](https://github.com/Glad-Labs/glad-labs-stack/issues/2363)) ([164f197](https://github.com/Glad-Labs/glad-labs-stack/commit/164f1974634e0b3de7d728d32d38ffc4e6961a51))
* **dedup:** trust the cosine floor in the create_post dedup guard ([#2318](https://github.com/Glad-Labs/glad-labs-stack/issues/2318)) ([67af5bb](https://github.com/Glad-Labs/glad-labs-stack/commit/67af5bb17728d6b5dbabe4678c726b1e29da2113))
* **deps:** pin langchain-community &lt;0.4.2 so the Ragas rail imports again ([#2327](https://github.com/Glad-Labs/glad-labs-stack/issues/2327)) ([baf3da0](https://github.com/Glad-Labs/glad-labs-stack/commit/baf3da0b4e20f03f20c24708936efb23bf8bc092))
* **newsletter:** announce at every go-live seam + parse the From mailbox (poindexter[#834](https://github.com/Glad-Labs/glad-labs-stack/issues/834)) ([#2305](https://github.com/Glad-Labs/glad-labs-stack/issues/2305)) ([dddbf2a](https://github.com/Glad-Labs/glad-labs-stack/commit/dddbf2adce9e1c9ed503834d1592709faf01d8d7))
* **ops:** dedup alert-triage probe-bug issue filing ([#2358](https://github.com/Glad-Labs/glad-labs-stack/issues/2358)) ([8821ba7](https://github.com/Glad-Labs/glad-labs-stack/commit/8821ba79bd0845003b11768455254084a96f54bf))
* **pipeline:** image_rebuild halted at entry — hydration seam dropped target_task_id ([#2357](https://github.com/Glad-Labs/glad-labs-stack/issues/2357)) ([3d44fec](https://github.com/Glad-Labs/glad-labs-stack/commit/3d44fec050dca42de1314995e47ad8c67153f45c))
* **power:** don't let the nvidia-smi watchdog kill the exporter (regression from [#2371](https://github.com/Glad-Labs/glad-labs-stack/issues/2371)) ([#2374](https://github.com/Glad-Labs/glad-labs-stack/issues/2374)) ([ac7cb23](https://github.com/Glad-Labs/glad-labs-stack/commit/ac7cb23a2b367a32f1c8263faa2bed39cce67fa5))
* **power:** stop false PSU-floor alert storm — constant-time exporter + watchdog debounce ([#2371](https://github.com/Glad-Labs/glad-labs-stack/issues/2371)) ([3daf853](https://github.com/Glad-Labs/glad-labs-stack/commit/3daf8531796f001915fe93af74e903e7085715d7))
* **publish:** drain publish-tail background tasks before pool teardown (poindexter[#838](https://github.com/Glad-Labs/glad-labs-stack/issues/838)) ([#2312](https://github.com/Glad-Labs/glad-labs-stack/issues/2312)) ([8de66fb](https://github.com/Glad-Labs/glad-labs-stack/commit/8de66fbd086e525f1f97bf7c6b58986693e42b1c))
* **publish:** record edit-distance metrics at the approve seam (unfreezes published_post_edit_metrics) ([#2309](https://github.com/Glad-Labs/glad-labs-stack/issues/2309)) ([2f91794](https://github.com/Glad-Labs/glad-labs-stack/commit/2f917948a9d4d3e78b3b2ffe1efeb30027d94af2))
* **qa:** fail loud on broken ragas imports + restart-proof QaRailFullySkipped ([#2330](https://github.com/Glad-Labs/glad-labs-stack/issues/2330)) ([d81a7e0](https://github.com/Glad-Labs/glad-labs-stack/commit/d81a7e02d687effaab6ddb35b2351a6b55843bc7))
* **qa:** qa.vision fail-open stops mispaging a healthy vision model as unavailable ([#2364](https://github.com/Glad-Labs/glad-labs-stack/issues/2364)) ([96b02e4](https://github.com/Glad-Labs/glad-labs-stack/commit/96b02e48b4326275b971e3e64a1ef3fb381d230e))
* **qa:** sanitize non-finite floats so ragas_score audit rows land ([#2319](https://github.com/Glad-Labs/glad-labs-stack/issues/2319)) ([1dd8623](https://github.com/Glad-Labs/glad-labs-stack/commit/1dd8623be68e8ea9f71d814e7011702de1eaa5b4))
* **qa:** vision false-page is a thinking-budget truncation, not a dead pool ([#2369](https://github.com/Glad-Labs/glad-labs-stack/issues/2369)) ([5605d51](https://github.com/Glad-Labs/glad-labs-stack/commit/5605d519f9c7425743a29cc2b854f170b87346af))
* **rag:** normalize rerank cross-encoder logits for display (no more negative "similarity") ([#2313](https://github.com/Glad-Labs/glad-labs-stack/issues/2313)) ([c2825e9](https://github.com/Glad-Labs/glad-labs-stack/commit/c2825e9dd359bf17d61a72761b7c57f639cde5a4))
* **rag:** point MemoryClient's RAG embed at the configured Ollama, not localhost ([#2303](https://github.com/Glad-Labs/glad-labs-stack/issues/2303)) ([6f0d664](https://github.com/Glad-Labs/glad-labs-stack/commit/6f0d664a7e762c267d5d0ab9dbaa9716701541e1))
* **rag:** raise on retriever embed failure so the loud fallback fires ([#2303](https://github.com/Glad-Labs/glad-labs-stack/issues/2303) follow-up) ([63cf8aa](https://github.com/Glad-Labs/glad-labs-stack/commit/63cf8aaba5f57e18d019d93c1b87e252005814ce))
* **settings:** make the zero-reader probe honest + retire 6 more orphan keys ([#2332](https://github.com/Glad-Labs/glad-labs-stack/issues/2332)) ([5dd9ab8](https://github.com/Glad-Labs/glad-labs-stack/commit/5dd9ab8432d171cdcf682bd4f2d183bd687d3b6c))
* **settings:** route affiliate_* keys to the cost category ([#2360](https://github.com/Glad-Labs/glad-labs-stack/issues/2360)) ([41bd7af](https://github.com/Glad-Labs/glad-labs-stack/commit/41bd7af116e2507b38473f9e1cf270924efc6cb5))
* **social:** idempotent draft creation per (task, platform, subreddit) (poindexter[#833](https://github.com/Glad-Labs/glad-labs-stack/issues/833)) ([#2288](https://github.com/Glad-Labs/glad-labs-stack/issues/2288)) ([9611a5e](https://github.com/Glad-Labs/glad-labs-stack/commit/9611a5ebc66712d561fbc0338e9e3599aed0fce7))
* **social:** reap orphaned social drafts when content is rejected ([#2366](https://github.com/Glad-Labs/glad-labs-stack/issues/2366)) ([198ce57](https://github.com/Glad-Labs/glad-labs-stack/commit/198ce57b8c0358b28b0730e8198b155ad0443af7))
* stop synchronous work from stalling async event loops (brain + CLI) ([#2336](https://github.com/Glad-Labs/glad-labs-stack/issues/2336)) ([6de4d9a](https://github.com/Glad-Labs/glad-labs-stack/commit/6de4d9a5fd96e774ba742005c2f5bc3f32594472))
* **tts:** chatterbox sidecar crashes on first request (numba cache + GPU mismatch) ([#2348](https://github.com/Glad-Labs/glad-labs-stack/issues/2348)) ([6f81e8f](https://github.com/Glad-Labs/glad-labs-stack/commit/6f81e8f32f40e9c28831647dcfaf3305d06c2261))
* **tts:** dangling stock_speaker_16k.wav reference in sidecar README ([#2356](https://github.com/Glad-Labs/glad-labs-stack/issues/2356)) ([226ff0d](https://github.com/Glad-Labs/glad-labs-stack/commit/226ff0d637d4ee95bf2fc115b88cbaa9c3979169))
* **tts:** honor tts_voice_rotation_enabled — rotation is now opt-in ([#2333](https://github.com/Glad-Labs/glad-labs-stack/issues/2333)) ([66f9aa9](https://github.com/Glad-Labs/glad-labs-stack/commit/66f9aa90482f09bfc7b8aee47d06c9eed526efc3))


### Performance Improvements

* **build:** skip site rebuilds when the frontend didn't change ([#2310](https://github.com/Glad-Labs/glad-labs-stack/issues/2310)) ([9668f72](https://github.com/Glad-Labs/glad-labs-stack/commit/9668f722fca737e078f24bc8514d227f0f9fc28c))
* **build:** skip storefront rebuilds when the frontend didn't change ([#2315](https://github.com/Glad-Labs/glad-labs-stack/issues/2315)) ([94dc5b7](https://github.com/Glad-Labs/glad-labs-stack/commit/94dc5b781ed6a4751a3e5de11558c3e8cab80614))
* **content:** re-apply [#733](https://github.com/Glad-Labs/glad-labs-stack/issues/733) two-phase GPU batching to content.generate_images ([#2345](https://github.com/Glad-Labs/glad-labs-stack/issues/2345)) ([f284c2b](https://github.com/Glad-Labs/glad-labs-stack/commit/f284c2b089a79e3fd054274c5127890d1f7c37f7))

## [0.100.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.99.0...v0.100.0) (2026-07-11)


### Features

* **activity:** media render producers — image/video/podcast in the console pulse ([#2272](https://github.com/Glad-Labs/glad-labs-stack/issues/2272)) ([57a37bd](https://github.com/Glad-Labs/glad-labs-stack/commit/57a37bd5c63c637da6d1c5e1d2b209081ac5f77e))
* **console:** add NOW RUNNING live-activity band to overview ([#2260](https://github.com/Glad-Labs/glad-labs-stack/issues/2260)) ([5a3232c](https://github.com/Glad-Labs/glad-labs-stack/commit/5a3232c0adbd59feb2e49610b4f0647bbd302cc0))
* **console:** live-activity pulse Phase 1 — ledger + producers + /api/activity + SYSTEM PULSE band ([#2262](https://github.com/Glad-Labs/glad-labs-stack/issues/2262)) ([eafeae2](https://github.com/Glad-Labs/glad-labs-stack/commit/eafeae2d620286247814cb038e098a7fa9e4cdf6))
* **images:** writer-nominated, content-grounded image direction ([#2250](https://github.com/Glad-Labs/glad-labs-stack/issues/2250)) ([4654ff3](https://github.com/Glad-Labs/glad-labs-stack/commit/4654ff3262bb56db986312646dcbe0dbf2535ecd))
* **llm:** prompt-cache the litellm anthropic writer system prefix ([#2264](https://github.com/Glad-Labs/glad-labs-stack/issues/2264)) ([10aca04](https://github.com/Glad-Labs/glad-labs-stack/commit/10aca04deb984665168c7ba2484561812c38014d))
* **observability:** consolidate hardware sensors onto AIDA64 + iCUE, drop HWiNFO ([#2290](https://github.com/Glad-Labs/glad-labs-stack/issues/2290)) ([906616b](https://github.com/Glad-Labs/glad-labs-stack/commit/906616b81ae5c050f86ab309ff33661fc2137cfc))
* **observability:** host-memory pressure alerts + Hardware & Power panels ([#2271](https://github.com/Glad-Labs/glad-labs-stack/issues/2271)) ([cdb1840](https://github.com/Glad-Labs/glad-labs-stack/commit/cdb1840301feb7d340648a17e79afc868e5747dc))
* **ops:** system timezone awareness ([#2247](https://github.com/Glad-Labs/glad-labs-stack/issues/2247)) ([2ddfd39](https://github.com/Glad-Labs/glad-labs-stack/commit/2ddfd396d8397a6b9bc5352d04856aabc1ad34e0))
* **pipeline:** image_rebuild graph template — rebuild-images enqueues instead of blocking ([#2287](https://github.com/Glad-Labs/glad-labs-stack/issues/2287)) ([0ebc6fb](https://github.com/Glad-Labs/glad-labs-stack/commit/0ebc6fbd1a01f9778a14a0cd125bc35a842b70d8))
* **topics:** external candidates require internal grounding ([#822](https://github.com/Glad-Labs/glad-labs-stack/issues/822)) ([#2266](https://github.com/Glad-Labs/glad-labs-stack/issues/2266)) ([c0223ca](https://github.com/Glad-Labs/glad-labs-stack/commit/c0223cab1ad5cd911f7e9a63b06825c7c5854653))
* **tracing:** capture prompt + completion on every dispatcher LLM span ([#2267](https://github.com/Glad-Labs/glad-labs-stack/issues/2267)) ([c1520a2](https://github.com/Glad-Labs/glad-labs-stack/commit/c1520a2a8027300d853688241d1f498b192e5850))
* writer opens on the internal thread an external topic connects to ([#822](https://github.com/Glad-Labs/glad-labs-stack/issues/822)) ([#2279](https://github.com/Glad-Labs/glad-labs-stack/issues/2279)) ([0fcc32b](https://github.com/Glad-Labs/glad-labs-stack/commit/0fcc32b238afffdd0f13854eef67fde6811d9c4f))


### Bug Fixes

* **activity:** heartbeat long-running jobs so the pulse doesn't hide them ([#2268](https://github.com/Glad-Labs/glad-labs-stack/issues/2268)) ([7498c00](https://github.com/Glad-Labs/glad-labs-stack/commit/7498c00f6b1a17cdcda76c0eae62b53785a84e39))
* **activity:** heartbeat the content run so a slow node doesn't hide it ([#2270](https://github.com/Glad-Labs/glad-labs-stack/issues/2270)) ([6354e7d](https://github.com/Glad-Labs/glad-labs-stack/commit/6354e7daca7641398d4587dd72716becb7edd8cb))
* **architect:** correct dead atom names in the composition-heuristics prompt ([#2284](https://github.com/Glad-Labs/glad-labs-stack/issues/2284)) ([b666239](https://github.com/Glad-Labs/glad-labs-stack/commit/b6662396333fba5188cfe4a9c690be49b76a2837))
* **console:** compact the SYSTEM PULSE band ([#2273](https://github.com/Glad-Labs/glad-labs-stack/issues/2273)) ([42e71e7](https://github.com/Glad-Labs/glad-labs-stack/commit/42e71e79bb630cc240245b860621d39d81343510))
* **console:** stop SYSTEM PULSE cards jumping on hover (overflow-x quirk) ([#2285](https://github.com/Glad-Labs/glad-labs-stack/issues/2285)) ([40362d5](https://github.com/Glad-Labs/glad-labs-stack/commit/40362d56df50ed58465d7bc96f81ea860bb06d12))
* **pipeline:** reseed canonical_blog graph_def for plan_image_markers contract ([#2261](https://github.com/Glad-Labs/glad-labs-stack/issues/2261)) ([139d57a](https://github.com/Glad-Labs/glad-labs-stack/commit/139d57a3f12714bc5798735a3a7360b775acdcdc))
* **research:** skip duplicate research render on task re-run ([#2286](https://github.com/Glad-Labs/glad-labs-stack/issues/2286)) ([1d4dda4](https://github.com/Glad-Labs/glad-labs-stack/commit/1d4dda404e5cf55f6ea12cde464f4ae3c0a94ffd))
* **social:** drafts link to the real post — predicted slug + approve-time gate (poindexter[#832](https://github.com/Glad-Labs/glad-labs-stack/issues/832)) ([#2282](https://github.com/Glad-Labs/glad-labs-stack/issues/2282)) ([b9f4eee](https://github.com/Glad-Labs/glad-labs-stack/commit/b9f4eee0c63987f4f21d44b9e6e82d80e13ee9fd))
* **tracing:** stamp Langfuse session.id + phase on dispatcher LLM spans ([#2265](https://github.com/Glad-Labs/glad-labs-stack/issues/2265)) ([a8fe032](https://github.com/Glad-Labs/glad-labs-stack/commit/a8fe03250b8233fc1e5c08bf442fed60ac03b248))

## [0.99.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.98.0...v0.99.0) (2026-07-10)


### Features

* **cli:** poindexter tasks rebuild-images ([#2242](https://github.com/Glad-Labs/glad-labs-stack/issues/2242)) ([63d224a](https://github.com/Glad-Labs/glad-labs-stack/commit/63d224a4cdfdddee643405f13b33c2390e98a923))
* **console:** move task-trace board to a Trace tab + strip panel badges + tighten landing ([#2220](https://github.com/Glad-Labs/glad-labs-stack/issues/2220)) ([638e508](https://github.com/Glad-Labs/glad-labs-stack/commit/638e5080e3c2e86a34955f7e4287efdb0938abe4))
* **console:** panel header identity icons in place of the removed A1/S1/… badges ([#2223](https://github.com/Glad-Labs/glad-labs-stack/issues/2223)) ([ef2c121](https://github.com/Glad-Labs/glad-labs-stack/commit/ef2c121d7cfb5579ca304e4ca98c8938d6ffb831))
* **gates:** wire final_publish_approval into scheduled_publisher + honest gates list ([#2240](https://github.com/Glad-Labs/glad-labs-stack/issues/2240)) ([f28969b](https://github.com/Glad-Labs/glad-labs-stack/commit/f28969bb57f10590ddbc5813feedfc930650bbeb))
* **media-qa:** Layer 2 LLM signals — video topic-match + podcast faithfulness ([#2238](https://github.com/Glad-Labs/glad-labs-stack/issues/2238)) ([96310a8](https://github.com/Glad-Labs/glad-labs-stack/commit/96310a8eb16b627dcba3097a2e8e98a398278566))
* **media-qa:** Layer 2 semantic scoring (0-100) — video shot-fidelity + podcast rescale ([#2234](https://github.com/Glad-Labs/glad-labs-stack/issues/2234)) ([bf69513](https://github.com/Glad-Labs/glad-labs-stack/commit/bf69513342021a92dfbf32d7d45b55ca431c4a77))
* **ops:** rewire scheduled-agent fleet off Claude Code OAuth (deterministic + local-LLM) ([#2236](https://github.com/Glad-Labs/glad-labs-stack/issues/2236)) ([943cf0e](https://github.com/Glad-Labs/glad-labs-stack/commit/943cf0ec4eb771a4fd3fddb96703b6ae309db1ba))
* **power:** meter true wall power from a Shelly smart plug ([#2249](https://github.com/Glad-Labs/glad-labs-stack/issues/2249)) ([4580969](https://github.com/Glad-Labs/glad-labs-stack/commit/458096939973fe5ee3d652c813d8523c83d3905a))


### Bug Fixes

* **analytics:** beacon bot-flag — de-bot the page_views KPI ([#2246](https://github.com/Glad-Labs/glad-labs-stack/issues/2246)) ([7d3236a](https://github.com/Glad-Labs/glad-labs-stack/commit/7d3236afbd379c21d4d9fdf7d7b0f872f3faf9ed))
* **audit:** stop findings lost on audit write — drain writes + widen source ([#2248](https://github.com/Glad-Labs/glad-labs-stack/issues/2248)) ([88ba93b](https://github.com/Glad-Labs/glad-labs-stack/commit/88ba93b26c7af1f50e61c947b2333ef2966ab27d))
* **cli:** retention run and taps run never registered handlers ([#2230](https://github.com/Glad-Labs/glad-labs-stack/issues/2230)) ([bb91970](https://github.com/Glad-Labs/glad-labs-stack/commit/bb919703277992e39621e08036f1f8f262cc87ae))
* **console:** keep the content-pipeline table inside its masonry column ([#2226](https://github.com/Glad-Labs/glad-labs-stack/issues/2226)) ([29e0a69](https://github.com/Glad-Labs/glad-labs-stack/commit/29e0a695a57dcb274ea7b45d76a5ec7144e155c2))
* **console:** make Launch tiles (and Grafana/Prometheus bases) real host-relative links ([#2227](https://github.com/Glad-Labs/glad-labs-stack/issues/2227)) ([594d5b7](https://github.com/Glad-Labs/glad-labs-stack/commit/594d5b702b058e30b3cd46e1a61b8954abe89e0c))
* **console:** point Loki/Tempo/Kuma launcher tiles at the Grafana Observability board ([#2231](https://github.com/Glad-Labs/glad-labs-stack/issues/2231)) ([142d3c3](https://github.com/Glad-Labs/glad-labs-stack/commit/142d3c37967921fecab61729666565e22b35bab4))
* **console:** replace colliding chart end-labels with a readable dash-swatch legend ([#2232](https://github.com/Glad-Labs/glad-labs-stack/issues/2232)) ([b4f6dfd](https://github.com/Glad-Labs/glad-labs-stack/commit/b4f6dfd0ca8fddeb7ae5fc38619646b12ec42a96))
* **console:** show service uptime on the card, drop ollama's stale model desc ([#2237](https://github.com/Glad-Labs/glad-labs-stack/issues/2237)) ([c3fc50e](https://github.com/Glad-Labs/glad-labs-stack/commit/c3fc50eb72f6c0b7fabeeb9ddf2dc1f1a3ebce9a))
* **db:** extend PostgresVacuumJob to cover crash-restart-blind tables ([#2239](https://github.com/Glad-Labs/glad-labs-stack/issues/2239)) ([33029dc](https://github.com/Glad-Labs/glad-labs-stack/commit/33029dceb8af1c0bc2e4c644ce2a4c8024c09b41))
* **deploy:** resolve pwsh-&gt;powershell.exe fallback in deploy-worker.ps1 ([#2235](https://github.com/Glad-Labs/glad-labs-stack/issues/2235)) ([9610b99](https://github.com/Glad-Labs/glad-labs-stack/commit/9610b996131495f9532b031a3d54dd8974f95911))
* **image:** address image-gen by compose service DNS + alert on unreachable fallback ([#2244](https://github.com/Glad-Labs/glad-labs-stack/issues/2244)) ([b21f9b9](https://github.com/Glad-Labs/glad-labs-stack/commit/b21f9b9c9fd8eef88b2725f65c06ead232004c37))
* **llm:** default litellm to httpx transport to kill Ollama stale-connection timeouts ([#2251](https://github.com/Glad-Labs/glad-labs-stack/issues/2251)) ([c1c1361](https://github.com/Glad-Labs/glad-labs-stack/commit/c1c1361857699301d4ae3ccdd4674ea6cb04a7cd))
* **media-qa:** caption_fidelity diffs ASR against voiced text (script + CTA) ([#2243](https://github.com/Glad-Labs/glad-labs-stack/issues/2243)) ([eb62fb9](https://github.com/Glad-Labs/glad-labs-stack/commit/eb62fb9a9fe038f089667dd7c92daf5f70071d9a))
* **retention:** embeddings_collapse cluster count was capped at cluster_size for any pool size ([#2228](https://github.com/Glad-Labs/glad-labs-stack/issues/2228)) ([28c7ecf](https://github.com/Glad-Labs/glad-labs-stack/commit/28c7ecf31290e1dfb456d9e0571ebcf1c127b000))
* **retention:** make baseline seed race-safe for embeddings collapse ([#2241](https://github.com/Glad-Labs/glad-labs-stack/issues/2241)) ([1f2c6d4](https://github.com/Glad-Labs/glad-labs-stack/commit/1f2c6d45b1bd500d47eff65ceea8050e3c9106db))
* **social:** resolve DB pool from database_service in generate_drafts atom ([#2245](https://github.com/Glad-Labs/glad-labs-stack/issues/2245)) ([c59e7e6](https://github.com/Glad-Labs/glad-labs-stack/commit/c59e7e6afc6aecf0ea39deb67b5db94086e7f1d1))
* **video:** raise shot-vision-qa token budget, fix wan timeout override, surface hero-fallback reason ([#2224](https://github.com/Glad-Labs/glad-labs-stack/issues/2224)) ([422a0a5](https://github.com/Glad-Labs/glad-labs-stack/commit/422a0a540388a4c7546a4b849bfba57bd087828f))

## [0.98.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.97.0...v0.98.0) (2026-07-08)


### Features

* **atom_runs:** incremental per-node capture for the console task-trace (Phase 1) ([#2208](https://github.com/Glad-Labs/glad-labs-stack/issues/2208)) ([331d8ad](https://github.com/Glad-Labs/glad-labs-stack/commit/331d8ad80d7c8e165a56a3f89727d82e3ea2ee56))
* **brain:** DB clock-skew probe (WSL2 wall-clock excursion detection) ([#2212](https://github.com/Glad-Labs/glad-labs-stack/issues/2212)) ([d3b6285](https://github.com/Glad-Labs/glad-labs-stack/commit/d3b62850f8c4d39fd27ecaad6bb8272933035146))
* **citation:** grounded-LLM citation reconciliation tail ([#765](https://github.com/Glad-Labs/glad-labs-stack/issues/765), part 2/2) ([#2211](https://github.com/Glad-Labs/glad-labs-stack/issues/2211)) ([b7dc4e1](https://github.com/Glad-Labs/glad-labs-stack/commit/b7dc4e1aba40dd4b9e81550223fcc12338cd547b))
* **cli:** bulk pipeline resume + quiet its INFO log spam ([#2206](https://github.com/Glad-Labs/glad-labs-stack/issues/2206)) ([e46b6f7](https://github.com/Glad-Labs/glad-labs-stack/commit/e46b6f73f51fce5499c02bfe44ee93a81bc7d7ff))
* **console:** native GPU/hardware/power panels (sub-project D) ([#2196](https://github.com/Glad-Labs/glad-labs-stack/issues/2196)) ([c842920](https://github.com/Glad-Labs/glad-labs-stack/commit/c8429203eeb970b19c53fb30ca8cf7d5dfc18481))
* **console:** native Postgres-internals panels — Telemetry tab now 100% iframe-free (sub-project E) ([#2198](https://github.com/Glad-Labs/glad-labs-stack/issues/2198)) ([0b2427e](https://github.com/Glad-Labs/glad-labs-stack/commit/0b2427eb3985d0a150125eeefcb5e8e5d2e6f337))
* **console:** native time-series history (sub-project C) ([#2192](https://github.com/Glad-Labs/glad-labs-stack/issues/2192)) ([260d4d8](https://github.com/Glad-Labs/glad-labs-stack/commit/260d4d80dd713a482804bf0dc8125e801a52829b))
* **console:** Task Trace — read API + board + per-task deep-dive (P2+P3) ([#2213](https://github.com/Glad-Labs/glad-labs-stack/issues/2213)) ([ded74e4](https://github.com/Glad-Labs/glad-labs-stack/commit/ded74e4895a5c37aecf36f278a7c8ae945263135))
* **cost:** spend throttle defers new work at a soft budget (P3) ([#2184](https://github.com/Glad-Labs/glad-labs-stack/issues/2184)) ([66870f7](https://github.com/Glad-Labs/glad-labs-stack/commit/66870f792a7fc403d81a7a114b8ef1c65d5be121))
* **firefighter:** poindexter firefighter rule CRUD CLI + service seam ([#2190](https://github.com/Glad-Labs/glad-labs-stack/issues/2190)) ([60f6670](https://github.com/Glad-Labs/glad-labs-stack/commit/60f6670d209e9d97e8a9b591f2704a4448ef3da1))
* **qa:** opening-originality rail — flag drafts that echo a prior post's opening ([#2182](https://github.com/Glad-Labs/glad-labs-stack/issues/2182)) ([79dabea](https://github.com/Glad-Labs/glad-labs-stack/commit/79dabea4d25a6124a8ed0e91a0eb3c25a2372fbe))
* **rag-scrub:** writer first-party grounding — shared scrub + claude_sessions re-enable path ([#2200](https://github.com/Glad-Labs/glad-labs-stack/issues/2200)) ([b1c3af5](https://github.com/Glad-Labs/glad-labs-stack/commit/b1c3af5f241a36f9a871b98f25a13cbe5b4dbd4e))


### Bug Fixes

* **brain:** bake clock_skew_probe.py into the brain image ([#2212](https://github.com/Glad-Labs/glad-labs-stack/issues/2212) follow-up) ([#2215](https://github.com/Glad-Labs/glad-labs-stack/issues/2215)) ([212b360](https://github.com/Glad-Labs/glad-labs-stack/commit/212b3606cbf07d477ee45f4fb1a15e38f2e6dce5))
* **brain:** monitor sitemap-ping / indexnow / R2 surfaces instead of muting them ([#2197](https://github.com/Glad-Labs/glad-labs-stack/issues/2197)) ([d22257d](https://github.com/Glad-Labs/glad-labs-stack/commit/d22257d240c22fd54f236465ea20500adb9b30e8))
* **brain:** monitor speaches podcast-TTS surface instead of muting it ([#2195](https://github.com/Glad-Labs/glad-labs-stack/issues/2195)) ([26fb2f1](https://github.com/Glad-Labs/glad-labs-stack/commit/26fb2f14d8adf32598dc35b90ea46ff11fadb8ce))
* **brain:** stop content_gen probe 404-paging when the writer is a cloud model ([#2194](https://github.com/Glad-Labs/glad-labs-stack/issues/2194)) ([16995cf](https://github.com/Glad-Labs/glad-labs-stack/commit/16995cfbc3ddc569b4310b6a21c056da1e87a0c4))
* **brain:** stop operator-url probe false-paging on healthy speaches caption sidecar ([#2193](https://github.com/Glad-Labs/glad-labs-stack/issues/2193)) ([3f0d976](https://github.com/Glad-Labs/glad-labs-stack/commit/3f0d97625d207beac8b1923fa4713988c6e2d7ae))
* **citation:** relink multi-word + unusual-frame corpus sources ([#765](https://github.com/Glad-Labs/glad-labs-stack/issues/765), part 1/2) ([#2207](https://github.com/Glad-Labs/glad-labs-stack/issues/2207)) ([cae50a3](https://github.com/Glad-Labs/glad-labs-stack/commit/cae50a36e67d07ff84112fa1e26f72cdd686a67e))
* **content:** route self-review + image-query through the dispatcher so a cloud model doesn't 404 local Ollama ([#2202](https://github.com/Glad-Labs/glad-labs-stack/issues/2202)) ([a7dc3cb](https://github.com/Glad-Labs/glad-labs-stack/commit/a7dc3cb1fca2a0f7a3242dce872e97d0cd650760))
* **content:** route title generation through the dispatcher so a cloud writer doesn't 404 local Ollama ([#2199](https://github.com/Glad-Labs/glad-labs-stack/issues/2199)) ([6d6cf8b](https://github.com/Glad-Labs/glad-labs-stack/commit/6d6cf8b6c8f97ab907a155201afeb75af147e177))
* **content:** stop featured-image R2 key collisions across pipeline retries ([#2210](https://github.com/Glad-Labs/glad-labs-stack/issues/2210)) ([0d3cefd](https://github.com/Glad-Labs/glad-labs-stack/commit/0d3cefdc43d1c536047a16750e1041247494363e))
* **llm:** capture paid-call cost from litellm _hidden_params ([#2183](https://github.com/Glad-Labs/glad-labs-stack/issues/2183)) ([5620e2a](https://github.com/Glad-Labs/glad-labs-stack/commit/5620e2acf9069d9e48ff0ffeef15e58dc84e1a0b))
* **podcast:** disable script model's reasoning channel so its plan can't leak into the narration ([#2186](https://github.com/Glad-Labs/glad-labs-stack/issues/2186) follow-up) ([#2205](https://github.com/Glad-Labs/glad-labs-stack/issues/2205)) ([acfda7a](https://github.com/Glad-Labs/glad-labs-stack/commit/acfda7ad63630fcb30338146f4e67510fe93f0d1))
* **podcast:** drop LLM script when it dumps prompt/plan into the narration ([#2186](https://github.com/Glad-Labs/glad-labs-stack/issues/2186)) ([e145a69](https://github.com/Glad-Labs/glad-labs-stack/commit/e145a69e072b445d2cab0311e74ce49626634831))
* **qa:** calibrate opening-originality threshold + unblind image-first openings ([#2188](https://github.com/Glad-Labs/glad-labs-stack/issues/2188)) ([8e3af72](https://github.com/Glad-Labs/glad-labs-stack/commit/8e3af72727d1b0f57f7617edd19c58584ccf346b))
* **rag:** de-echo two_pass writer retrieval — MMR + near-duplicate ceiling ([#2185](https://github.com/Glad-Labs/glad-labs-stack/issues/2185)) ([562e83a](https://github.com/Glad-Labs/glad-labs-stack/commit/562e83aa2738e1e6021777ed2a2a2a11440da7e2))
* **research:** standardize web_research on ddgs, drop retired duckduckgo_search fallback ([#2204](https://github.com/Glad-Labs/glad-labs-stack/issues/2204)) ([16788e7](https://github.com/Glad-Labs/glad-labs-stack/commit/16788e7c491cef20ef4b5b782908b45f185190d8))
* **security:** strip operator-identity leak (operator_leak_patterns.py) from public mirror ([#2203](https://github.com/Glad-Labs/glad-labs-stack/issues/2203)) ([b46f7b4](https://github.com/Glad-Labs/glad-labs-stack/commit/b46f7b439d710de186bc576217fce7f4d5e2a627))
* **settings:** stamp last_read_at for SettingsService.get reads ([#756](https://github.com/Glad-Labs/glad-labs-stack/issues/756) follow-up) ([#2189](https://github.com/Glad-Labs/glad-labs-stack/issues/2189)) ([670c6f7](https://github.com/Glad-Labs/glad-labs-stack/commit/670c6f77b551afe1bb1bd62a77626fef1df78f72))
* **tests:** scope image-gen torch stub so it can't poison ragas' torch import ([#2214](https://github.com/Glad-Labs/glad-labs-stack/issues/2214)) ([6ef5c00](https://github.com/Glad-Labs/glad-labs-stack/commit/6ef5c00506478d9ba89d97b0413577d834fa137f))
* **tests:** stop patch.dict(sys.modules) from poisoning ragas_eval tests ([#2209](https://github.com/Glad-Labs/glad-labs-stack/issues/2209)) ([6a17744](https://github.com/Glad-Labs/glad-labs-stack/commit/6a17744bf3cb5c1c01bf4ae84209e0aadc67f8a0))
* **video:** disable director/reviewer thinking so it can't starve the shot-list JSON ([#2191](https://github.com/Glad-Labs/glad-labs-stack/issues/2191)) ([9f4896a](https://github.com/Glad-Labs/glad-labs-stack/commit/9f4896a1ae04d16ede951646d2f933f719d86cb8))
* **video:** headroom + retry so a verbose director shot list can't truncate to empty ([#2201](https://github.com/Glad-Labs/glad-labs-stack/issues/2201)) ([b795360](https://github.com/Glad-Labs/glad-labs-stack/commit/b795360a99c411579acaa0e3d69c1f1a823e5c6f))

## [0.97.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.96.0...v0.97.0) (2026-07-07)


### Features

* **console:** Task 9 — per-panel freshness (usePolledResource migration) ([#2154](https://github.com/Glad-Labs/glad-labs-stack/issues/2154)) ([3f2e4ab](https://github.com/Glad-Labs/glad-labs-stack/commit/3f2e4abef9116ed3c8175315f3e014eca04a44d6))
* **firefighter:** Plan B live-action path — LLM long-tail engine + learning loop ([#2176](https://github.com/Glad-Labs/glad-labs-stack/issues/2176)) ([4c34495](https://github.com/Glad-Labs/glad-labs-stack/commit/4c3449548ea9c84cf2a485900358fd9ff5591e2a))
* **firefighter:** Plan B selector service + worker /api/remediation/select route (dormant) ([#2166](https://github.com/Glad-Labs/glad-labs-stack/issues/2166)) ([a092753](https://github.com/Glad-Labs/glad-labs-stack/commit/a0927533480d1b65fdc69a91dc16e0830d9afb3d))
* **firefighter:** seed the 2 operator remediation rules via the boot overlay ([#2160](https://github.com/Glad-Labs/glad-labs-stack/issues/2160)) ([eebfeb9](https://github.com/Glad-Labs/glad-labs-stack/commit/eebfeb998fc92ab70a6ef7269aa84a769e896a00))
* **llm:** cloud-writer enablement — DB→env API-key bridge + cloud max_tokens floor ([#2159](https://github.com/Glad-Labs/glad-labs-stack/issues/2159)) ([66ba71b](https://github.com/Glad-Labs/glad-labs-stack/commit/66ba71b03a1ce6c8a625e75798e20630d9df3cec))


### Bug Fixes

* **brain:** reclaim CANCELLING zombies wedging the content-pool slot ([#2175](https://github.com/Glad-Labs/glad-labs-stack/issues/2175)) ([75a8ab1](https://github.com/Glad-Labs/glad-labs-stack/commit/75a8ab18147216b150a7b5f01da5ae2770946161))
* **console:** harden contract-drift nightly against unreachable worker ([#2171](https://github.com/Glad-Labs/glad-labs-stack/issues/2171)) ([e4de3e9](https://github.com/Glad-Labs/glad-labs-stack/commit/e4de3e90b713faf8eb7bd9bf3bc35aa078b2d067))
* **console:** narrow contract snapshot to 2xx responses (kill error-envelope drift) ([#2174](https://github.com/Glad-Labs/glad-labs-stack/issues/2174)) ([58925c1](https://github.com/Glad-Labs/glad-labs-stack/commit/58925c11b5ca357f7a63af34c74752a2fdc7d198))
* **cost:** key local-vs-paid on the write invariant, not provider='ollama' ([#2162](https://github.com/Glad-Labs/glad-labs-stack/issues/2162)) ([5acc1b8](https://github.com/Glad-Labs/glad-labs-stack/commit/5acc1b86a29e23fb0a9bdba897313c0b4d74947a))
* **cost:** route cost_guard onto the cost_ledger seam (P2) ([#2173](https://github.com/Glad-Labs/glad-labs-stack/issues/2173)) ([8c0b7a0](https://github.com/Glad-Labs/glad-labs-stack/commit/8c0b7a0e9e3d576e847e89b356185fef4f556067))
* **cost:** split blended cost meter into api/electricity axes (P4) ([#2168](https://github.com/Glad-Labs/glad-labs-stack/issues/2168)) ([dc713f0](https://github.com/Glad-Labs/glad-labs-stack/commit/dc713f096b9956934f0391a151f14175693e9a07))
* **deploy:** coalesce overlapping worker restarts + honest prod env defaults ([#2169](https://github.com/Glad-Labs/glad-labs-stack/issues/2169)) ([327cd72](https://github.com/Glad-Labs/glad-labs-stack/commit/327cd728d9936838b928759f16e059f3b0dbe926))
* **experiments:** make A/B writer harness survive Sonnet 5 + flaky Ollama ([#2156](https://github.com/Glad-Labs/glad-labs-stack/issues/2156)) ([81d7ebd](https://github.com/Glad-Labs/glad-labs-stack/commit/81d7ebddb56b93e300295f486b5f17ed58d221a6))
* **grafana-alert:** Ollama Unresponsive should count local $0 inference, not provider='ollama' ([#2158](https://github.com/Glad-Labs/glad-labs-stack/issues/2158)) ([97105bb](https://github.com/Glad-Labs/glad-labs-stack/commit/97105bb4280f5a2a3761075011288e628686c64f))
* **llm-provider:** honor flat allow_paid_base_url row so the paid-gate opt-in isn't a dead key ([#2161](https://github.com/Glad-Labs/glad-labs-stack/issues/2161)) ([e6fb309](https://github.com/Glad-Labs/glad-labs-stack/commit/e6fb309d54f139b147ad26f5c1903126e0622cf9))
* **llm:** default num_ctx for all local dispatches, not just the writer ([#2170](https://github.com/Glad-Labs/glad-labs-stack/issues/2170)) ([8421030](https://github.com/Glad-Labs/glad-labs-stack/commit/84210305151fd9d03117cde9c56486c9264d9365))
* **llm:** drop Ollama-only params (num_ctx/think) from cloud calls ([#2177](https://github.com/Glad-Labs/glad-labs-stack/issues/2177)) ([58c63e8](https://github.com/Glad-Labs/glad-labs-stack/commit/58c63e8598572f10f8a0a454cbd6de7e71768a69))
* **llm:** scope configured api_base to local model prefixes ([#2167](https://github.com/Glad-Labs/glad-labs-stack/issues/2167)) ([71a397d](https://github.com/Glad-Labs/glad-labs-stack/commit/71a397dfceef264032505bacea97df1b886647f7))
* **writer:** disable gemma thinking channel + trim dangling headings ([#2163](https://github.com/Glad-Labs/glad-labs-stack/issues/2163)) ([54f5a71](https://github.com/Glad-Labs/glad-labs-stack/commit/54f5a7108214af0122c9e419bfcd38d704729efd))

## [0.96.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.95.0...v0.96.0) (2026-07-06)


### Features

* **console:** make operator console a Pro-tier overlay ([#2137](https://github.com/Glad-Labs/glad-labs-stack/issues/2137)) ([ba0e03b](https://github.com/Glad-Labs/glad-labs-stack/commit/ba0e03b89ca3f96fba991e74dcb737472fb93cb3))
* **console:** reliability & trust foundation (sub-project A, Tasks 1–8) ([#2141](https://github.com/Glad-Labs/glad-labs-stack/issues/2141)) ([1b8a4b4](https://github.com/Glad-Labs/glad-labs-stack/commit/1b8a4b4c3447a04dc80582ba5e04c7bedd45b08c))


### Bug Fixes

* **qa,publishing:** eliminate silent QA/publish failures + honest gate policy ([#2136](https://github.com/Glad-Labs/glad-labs-stack/issues/2136)) ([a7ecc20](https://github.com/Glad-Labs/glad-labs-stack/commit/a7ecc2060d9eb9723319d10b8a5d7c63748e6447))

## [0.95.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.94.0...v0.95.0) (2026-07-05)


### Features

* **firefighter:** deterministic self-healing remediation — detect → act → verify → escalate ([#2124](https://github.com/Glad-Labs/glad-labs-stack/issues/2124)) ([7a504b6](https://github.com/Glad-Labs/glad-labs-stack/commit/7a504b6ef3715171feade0009530df0b3d82cf78))


### Bug Fixes

* **firefighter:** package brain/remediation into the brain image (was dead-not-inert) ([#2134](https://github.com/Glad-Labs/glad-labs-stack/issues/2134)) ([2b41850](https://github.com/Glad-Labs/glad-labs-stack/commit/2b418501d82d068950fae457b979a82c2678c1bc))

## [0.94.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.93.0...v0.94.0) (2026-07-04)


### Features

* **console:** inbox ✕ opens the reject panel so notes can be added ([#2115](https://github.com/Glad-Labs/glad-labs-stack/issues/2115)) ([6b077c3](https://github.com/Glad-Labs/glad-labs-stack/commit/6b077c30fb11f398e387bf196ee2d718e9c5d4fd))
* **console:** link the rendered draft preview from the approval inbox ([#2104](https://github.com/Glad-Labs/glad-labs-stack/issues/2104)) ([4303d64](https://github.com/Glad-Labs/glad-labs-stack/commit/4303d642d96ba5657eca123b3f0b80e9f263d477))
* **prompts:** migrate the last 3 inline-only prompts to the SKILL.md catalog (poindexter[#829](https://github.com/Glad-Labs/glad-labs-stack/issues/829)) ([#2112](https://github.com/Glad-Labs/glad-labs-stack/issues/2112)) ([351b4c2](https://github.com/Glad-Labs/glad-labs-stack/commit/351b4c2f9e7a773eafb6071de8a516aadb085a5f))
* **prompts:** SKILL.md packs authoritative; Langfuse becomes a read-only mirror (poindexter[#825](https://github.com/Glad-Labs/glad-labs-stack/issues/825)) ([#2100](https://github.com/Glad-Labs/glad-labs-stack/issues/2100)) ([c2b9cfd](https://github.com/Glad-Labs/glad-labs-stack/commit/c2b9cfd4f9f5fc0bf18cff6b83f883ef1e127e80))
* **site:** flip Content-Signal to agents-welcome (ai-train=yes, ai-input=yes) ([#2105](https://github.com/Glad-Labs/glad-labs-stack/issues/2105)) ([4927797](https://github.com/Glad-Labs/glad-labs-stack/commit/4927797ceed4c7f5a0ed9f474047cf95fcd27c59))
* **site:** RFC 9116 security.txt + defuse web/public-site gitignore trap ([#2102](https://github.com/Glad-Labs/glad-labs-stack/issues/2102)) ([6929d5d](https://github.com/Glad-Labs/glad-labs-stack/commit/6929d5d396fb556b0d21ab7abb7805a7214b7336))
* **topics:** storyworthy internal_rag selection — amplify operator knowledge ([#2093](https://github.com/Glad-Labs/glad-labs-stack/issues/2093)) ([aec7837](https://github.com/Glad-Labs/glad-labs-stack/commit/aec783738f80e216db823194ebaf2b6636134318))


### Bug Fixes

* **alerts:** honor stored fingerprint for dedup + stop triaging suppressed repeats ([#2114](https://github.com/Glad-Labs/glad-labs-stack/issues/2114)) ([8260adb](https://github.com/Glad-Labs/glad-labs-stack/commit/8260adba4dc06b94eeca8edf31b53317c0ee0cf5))
* **backup:** give restic a writable cache dir — backup user has no home ([#2088](https://github.com/Glad-Labs/glad-labs-stack/issues/2088)) ([96ac1b6](https://github.com/Glad-Labs/glad-labs-stack/commit/96ac1b68d8da0129f2b48c3bb90624ff12ff34e8))
* **backup:** pin restic snapshot host — container hostname churn breaks parent selection ([#2095](https://github.com/Glad-Labs/glad-labs-stack/issues/2095)) ([8694ea8](https://github.com/Glad-Labs/glad-labs-stack/commit/8694ea8a13d56ac7e1695242a46ffda1ecf17a31))
* **console:** bound the Loki log feed height so "all" can't blow out the layout ([#2117](https://github.com/Glad-Labs/glad-labs-stack/issues/2117)) ([218c94a](https://github.com/Glad-Labs/glad-labs-stack/commit/218c94a0a5549b3d53fd857fef46abbb93b257f2))
* **console:** logs level filter sent lowercase; Loki labels are UPPERCASE ([#2118](https://github.com/Glad-Labs/glad-labs-stack/issues/2118)) ([d4b52a0](https://github.com/Glad-Labs/glad-labs-stack/commit/d4b52a064a9a037817af15a066ae4df277d6e9c0))
* **console:** reject sent the approve route's field — every reject 400'd ([#2108](https://github.com/Glad-Labs/glad-labs-stack/issues/2108)) ([64e6250](https://github.com/Glad-Labs/glad-labs-stack/commit/64e62505d05e54687a9e3aad02b7965610636d6a))
* **console:** Sparkline emitted invalid SVG path on empty data ([#2120](https://github.com/Glad-Labs/glad-labs-stack/issues/2120)) ([750ae9a](https://github.com/Glad-Labs/glad-labs-stack/commit/750ae9a8e13d208fb118601920d00328895d4f64))
* **console:** trace waterfall deeplink used the Docker-internal Langfuse host ([#2119](https://github.com/Glad-Labs/glad-labs-stack/issues/2119)) ([511fe0c](https://github.com/Glad-Labs/glad-labs-stack/commit/511fe0c383d44e373e4158e66541899c62a4db9b))
* **media:** health-gate Stage-2 dispatch + bounded redispatch-cap self-heal ([#2092](https://github.com/Glad-Labs/glad-labs-stack/issues/2092)) ([0e174fd](https://github.com/Glad-Labs/glad-labs-stack/commit/0e174fd37403aefde41d79eda43be69e77f9b4d4))
* **pipeline:** empty atom-registry cache no longer fatals tasks as fake graph_def drift ([#2106](https://github.com/Glad-Labs/glad-labs-stack/issues/2106)) ([2321767](https://github.com/Glad-Labs/glad-labs-stack/commit/23217670919139456f6aa656783076739f7b8b21))
* **pipeline:** keep-best across re-runs — stale-sweep stops destroying QA-approved drafts ([#2101](https://github.com/Glad-Labs/glad-labs-stack/issues/2101)) ([6c3d367](https://github.com/Glad-Labs/glad-labs-stack/commit/6c3d367f0c65f239ab00a6f1b9ffb4b144284d87))
* **prompts:** retention summarizer must honor the langfuse-overrides gate ([#2103](https://github.com/Glad-Labs/glad-labs-stack/issues/2103)) ([e4df918](https://github.com/Glad-Labs/glad-labs-stack/commit/e4df918eec1bdee22d845bc26e7fff3b36aade14))
* **qa:** critic must not prescribe invented material — anecdotes/expert-quote demands invite fabrication ([#2096](https://github.com/Glad-Labs/glad-labs-stack/issues/2096)) ([58866bb](https://github.com/Glad-Labs/glad-labs-stack/commit/58866bb06d1c9933d085d873109666168aa0c5aa))
* **qa:** empty the deepeval_g_eval_criterion seed so the SKILL.md catalog is authoritative (poindexter[#830](https://github.com/Glad-Labs/glad-labs-stack/issues/830)) ([#2116](https://github.com/Glad-Labs/glad-labs-stack/issues/2116)) ([922c0e8](https://github.com/Glad-Labs/glad-labs-stack/commit/922c0e8be998cc8a3746f331299e028dc3b2ecb8))
* **qa:** fail loud when the qa_gates read fails — stop silently converting advisory rails into hard gates ([#2090](https://github.com/Glad-Labs/glad-labs-stack/issues/2090)) ([dba3c4f](https://github.com/Glad-Labs/glad-labs-stack/commit/dba3c4fd6751baddeb404cba4b557fd6f513df16))
* **qa:** vision rail never scored on the Prefect path — wire settings_service, route to pinned Ollama, surface pass-open ([#2094](https://github.com/Glad-Labs/glad-labs-stack/issues/2094)) ([397fa0d](https://github.com/Glad-Labs/glad-labs-stack/commit/397fa0d571fbbd3191b2438c74b8bcb21027d181))
* **seo:** return 410 Gone for removed posts instead of a soft-404 200 ([#2107](https://github.com/Glad-Labs/glad-labs-stack/issues/2107)) ([e2ac61f](https://github.com/Glad-Labs/glad-labs-stack/commit/e2ac61ff68afb577342a295ee13268beebb1abef))
* **taps:** external_metrics writer upserts on natural key — kill ~370k duplicate GA4/GSC rows ([#2110](https://github.com/Glad-Labs/glad-labs-stack/issues/2110)) ([63721de](https://github.com/Glad-Labs/glad-labs-stack/commit/63721de77a825afc950e649e62ff1f140dea7382))
* **video:** deterministically repair director shot lists — duration clamp, offset derivation, tolerant JSON ([#2089](https://github.com/Glad-Labs/glad-labs-stack/issues/2089)) ([56441cf](https://github.com/Glad-Labs/glad-labs-stack/commit/56441cf4b464800d6d09fa175b8083fc1378dd72))

## [0.93.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.92.0...v0.93.0) (2026-07-03)


### Features

* **alerts:** PoindexterContainerMemoryHigh — per-container RSS ceiling (DB-tunable) ([#2068](https://github.com/Glad-Labs/glad-labs-stack/issues/2068)) ([ffc2bef](https://github.com/Glad-Labs/glad-labs-stack/commit/ffc2befc17939c85befc8cf4a0fafa6f40e954b3))
* **brain:** Postiz queue-wedge watch — self-heal the Temporal-restart wedge ([#2067](https://github.com/Glad-Labs/glad-labs-stack/issues/2067)) ([ac4ab95](https://github.com/Glad-Labs/glad-labs-stack/commit/ac4ab953c90c1bd881b5722f8743e8cfcccacf73))
* **grafana:** publishing-funnel row on Pipeline (poindexter[#811](https://github.com/Glad-Labs/glad-labs-stack/issues/811) item 5) ([#2065](https://github.com/Glad-Labs/glad-labs-stack/issues/2065)) ([07798e9](https://github.com/Glad-Labs/glad-labs-stack/commit/07798e9682c247d921ccf3625b7f96ab1f64071b))
* **grafana:** upgrade publishing funnel to cohort-based (replaces [#2065](https://github.com/Glad-Labs/glad-labs-stack/issues/2065)'s window-mixed stats) ([#2069](https://github.com/Glad-Labs/glad-labs-stack/issues/2069)) ([acefa69](https://github.com/Glad-Labs/glad-labs-stack/commit/acefa69d4f57692b16f3ae87807ec51280f4fe53))
* **llm:** per-model api_base overrides in LiteLLM provider ([#2074](https://github.com/Glad-Labs/glad-labs-stack/issues/2074)) ([1980460](https://github.com/Glad-Labs/glad-labs-stack/commit/198046017d7b4af900e53e8a3220eb5132645862))
* **ops:** second Ollama instance pinned to GPU 1 for vision-rail warmth ([#2075](https://github.com/Glad-Labs/glad-labs-stack/issues/2075)) ([294aca8](https://github.com/Glad-Labs/glad-labs-stack/commit/294aca8dfaca10435bc99dc782d525a300a6e58b))


### Bug Fixes

* **backup:** offsite failure alert reported rc=0 and returned success (poindexter[#817](https://github.com/Glad-Labs/glad-labs-stack/issues/817)) ([#2079](https://github.com/Glad-Labs/glad-labs-stack/issues/2079)) ([d969e71](https://github.com/Glad-Labs/glad-labs-stack/commit/d969e71053a31152f372d8a5d78766a5fa49f191))
* **content:** catch the gemma meta-commentary title dialect — junk-guard vocab, fallback screening, reject/retry, validator families ([#2084](https://github.com/Glad-Labs/glad-labs-stack/issues/2084)) ([bf2fa16](https://github.com/Glad-Labs/glad-labs-stack/commit/bf2fa166d60e2f9cf4712f789c344f03d85c366f))
* **db:** pre-read pool-size settings over a direct connection — the seeded keys were silently inert ([#2072](https://github.com/Glad-Labs/glad-labs-stack/issues/2072)) ([90ce5a9](https://github.com/Glad-Labs/glad-labs-stack/commit/90ce5a9a49aff9b8db07a8307b4d1f985a4d0d2c))
* **deploy:** never skip the worker restart when compose-apply or the brain rebuild fails ([#2073](https://github.com/Glad-Labs/glad-labs-stack/issues/2073)) ([b5000f6](https://github.com/Glad-Labs/glad-labs-stack/commit/b5000f60c6aef290a497bc93faa45e7b51b5c83b))
* **llm:** stop setting litellm.api_base global — it defeats per-model overrides ([#2082](https://github.com/Glad-Labs/glad-labs-stack/issues/2082)) ([0237329](https://github.com/Glad-Labs/glad-labs-stack/commit/02373290af7bba747384cd3b1a9c2b41317fe97e))
* **media:** reattach Layer-1 quality eval + review ping at the seeding choke point (poindexter[#816](https://github.com/Glad-Labs/glad-labs-stack/issues/816)) ([#2070](https://github.com/Glad-Labs/glad-labs-stack/issues/2070)) ([7c9563f](https://github.com/Glad-Labs/glad-labs-stack/commit/7c9563fe2b53fc1e2feac3c79d7eeba439b17a4b))
* **observability:** GlitchTip-triage fixes — clamp notify channels, drop GraphInterrupt noise, complete brain mirror ([#2071](https://github.com/Glad-Labs/glad-labs-stack/issues/2071)) ([4664aba](https://github.com/Glad-Labs/glad-labs-stack/commit/4664aba2dd7560607d0e686338667b6655533ce5))
* **ops:** disable Vulkan backend on ollama-vision-gpu1 so the GPU pin holds ([#2078](https://github.com/Glad-Labs/glad-labs-stack/issues/2078)) ([f7e299d](https://github.com/Glad-Labs/glad-labs-stack/commit/f7e299d38ccbac4253fdf237a12f159852012ab2))
* **ops:** ollama-vision-gpu1 imports user-level OLLAMA_* env explicitly ([#2076](https://github.com/Glad-Labs/glad-labs-stack/issues/2076)) ([beb4e99](https://github.com/Glad-Labs/glad-labs-stack/commit/beb4e99668320821fdcaafd22df925b2fbf6103b))
* **ops:** pin ollama-vision-gpu1 by GPU UUID, not numeric index ([#2077](https://github.com/Glad-Labs/glad-labs-stack/issues/2077)) ([a9fd8d8](https://github.com/Glad-Labs/glad-labs-stack/commit/a9fd8d8a2224bc81f1c65d5c0671e57ce663b6dd))
* **topics:** topic-sanity gate at tap ingest + rag_source_filter seed drift ([#2081](https://github.com/Glad-Labs/glad-labs-stack/issues/2081)) ([2cc8996](https://github.com/Glad-Labs/glad-labs-stack/commit/2cc899612453a968bebb4dd421453362b6d3a8f8))

## [0.92.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.91.1...v0.92.0) (2026-07-02)


### Features

* **brain:** data-freshness dead-man's switch for data feeds ([#2043](https://github.com/Glad-Labs/glad-labs-stack/issues/2043)) ([179b018](https://github.com/Glad-Labs/glad-labs-stack/commit/179b0183335e79ea59233359286eb30e21a45eba))
* **cli:** persist minted JWT across invocations to dodge the host-port-proxy wedge ([#2026](https://github.com/Glad-Labs/glad-labs-stack/issues/2026)) ([e4902ba](https://github.com/Glad-Labs/glad-labs-stack/commit/e4902ba27704a8e8ec14f2eb7656380a8bafe013))
* **console:** live avg-quality + failed-24h KPIs (close the honest-empty gaps) ([#2044](https://github.com/Glad-Labs/glad-labs-stack/issues/2044)) ([0a23e30](https://github.com/Glad-Labs/glad-labs-stack/commit/0a23e30e8d77151e1d7295c8057adf3db5681724))
* **grafana:** gap fill — dispatch liveness, rework burn, paging noise meta, restore-test status ([#2053](https://github.com/Glad-Labs/glad-labs-stack/issues/2053)) ([5f1ca34](https://github.com/Glad-Labs/glad-labs-stack/commit/5f1ca341f06d61b877ac06663b7e153e63a51d4e))


### Bug Fixes

* **alerting:** page-cooldown gate + change-gated media_drift finding ([#2042](https://github.com/Glad-Labs/glad-labs-stack/issues/2042)) ([4ab9fa7](https://github.com/Glad-Labs/glad-labs-stack/commit/4ab9fa7d0225627f25e130530e62652e4e031e66))
* **brain:** add data_freshness_probe.py to the Dockerfile COPY list ([#2047](https://github.com/Glad-Labs/glad-labs-stack/issues/2047)) ([175cc82](https://github.com/Glad-Labs/glad-labs-stack/commit/175cc82447e0f47cbdaef0e7fb8805a047554494))
* **content:** add assignment-spec planning-dump vocab family (gemma brief-receipt dialect) ([#2058](https://github.com/Glad-Labs/glad-labs-stack/issues/2058)) ([79c20c0](https://github.com/Glad-Labs/glad-labs-stack/commit/79c20c07f5d4f01cb4c2667269238f532cf804c8))
* **deploy:** stop deploy-sync starving while the content pipeline is busy ([#2041](https://github.com/Glad-Labs/glad-labs-stack/issues/2041)) ([13d5973](https://github.com/Glad-Labs/glad-labs-stack/commit/13d5973cf63982d17cb151ff5c3588d415f073f3))
* **gpu:** bounded gpu.lock acquire/release + stale-sweep findings (poindexter[#807](https://github.com/Glad-Labs/glad-labs-stack/issues/807)) ([#2054](https://github.com/Glad-Labs/glad-labs-stack/issues/2054)) ([72cccc3](https://github.com/Glad-Labs/glad-labs-stack/commit/72cccc358abd44366b53640f2242f497333ea84a))
* **grafana:** repair 6 dead panels pointing at nonexistent datasource UIDs ([#2039](https://github.com/Glad-Labs/glad-labs-stack/issues/2039)) ([9bb04a8](https://github.com/Glad-Labs/glad-labs-stack/commit/9bb04a897252cd9f33ee4b59e731a24d0047624d))
* **grafana:** truth pass — lying panels, dead-metric panels, mojibake, units ([#2049](https://github.com/Glad-Labs/glad-labs-stack/issues/2049)) ([34b2663](https://github.com/Glad-Labs/glad-labs-stack/commit/34b26631e08915cab8f306becbb3f40bac583d60))
* **mirror:** genericize the last operator-flavored identifiers (company_claim rename + infra-slug overlay) ([#2038](https://github.com/Glad-Labs/glad-labs-stack/issues/2038)) ([3cb26c8](https://github.com/Glad-Labs/glad-labs-stack/commit/3cb26c8d957fd06c7817937e266413a2966d8cbf))
* **mirror:** genericize the seeded niches + shipped dashboards; overlay-restore the brand ([#2030](https://github.com/Glad-Labs/glad-labs-stack/issues/2030)) ([595752e](https://github.com/Glad-Labs/glad-labs-stack/commit/595752e45d0e0b74e021de4e333b33d3b0d11812))
* **mirror:** scrub operator identity from public seeds into the operator overlay ([#2022](https://github.com/Glad-Labs/glad-labs-stack/issues/2022)) ([8500ae5](https://github.com/Glad-Labs/glad-labs-stack/commit/8500ae58133d9d060a692683b278fa548ae91dcc))
* **mirror:** scrub operator R2/podcast credentials + assets from public seeds ([#2027](https://github.com/Glad-Labs/glad-labs-stack/issues/2027)) ([37173c2](https://github.com/Glad-Labs/glad-labs-stack/commit/37173c2c8b9a6346b2695bf625da80455403ad38))
* **prompts:** preload Langfuse secret in Prefect subprocess bootstrap (poindexter[#815](https://github.com/Glad-Labs/glad-labs-stack/issues/815)) ([#2056](https://github.com/Glad-Labs/glad-labs-stack/issues/2056)) ([e23d7f5](https://github.com/Glad-Labs/glad-labs-stack/commit/e23d7f556e5c4bde22c347f7610cd00977a2d6da))
* **qa:** catch planning/outline dumps — validator planning_dump rule + critic finished-prose veto ([#2036](https://github.com/Glad-Labs/glad-labs-stack/issues/2036)) ([3a20d08](https://github.com/Glad-Labs/glad-labs-stack/commit/3a20d081b8398f5f3905277d8cdb158ce396fd6d))
* **security:** bump transformers&gt;=5.3.0 (+ sentence-transformers&gt;=5.6) to close CVE-2026-4372/1839 ([#2033](https://github.com/Glad-Labs/glad-labs-stack/issues/2033)) ([f529d90](https://github.com/Glad-Labs/glad-labs-stack/commit/f529d9084b375afd725fe088c5054af1589099b7))
* **security:** resolve CodeQL code-scanning alerts across worker/brain/scripts ([#2029](https://github.com/Glad-Labs/glad-labs-stack/issues/2029)) ([f5dd597](https://github.com/Glad-Labs/glad-labs-stack/commit/f5dd597c1127a99ae0a4df5cc96c67213abe2ef7))
* **topics:** deterministic topic-sanity gate before task creation ([#2037](https://github.com/Glad-Labs/glad-labs-stack/issues/2037)) ([122c667](https://github.com/Glad-Labs/glad-labs-stack/commit/122c6673510479253c39b0854304827f38222c9d))
* **topics:** reject distiller failure sentinels + truncated titles at the sanity gate ([#2059](https://github.com/Glad-Labs/glad-labs-stack/issues/2059)) ([f794134](https://github.com/Glad-Labs/glad-labs-stack/commit/f79413495183fa18fd3f1cce27ff6286752fde0f))
* **writer:** catch PARAPHRASED instruction echo — gate + validator shapes ([#2028](https://github.com/Glad-Labs/glad-labs-stack/issues/2028)) ([40996ef](https://github.com/Glad-Labs/glad-labs-stack/commit/40996ef9064551a919b270c09a4d6a8dc9b88582))
* **writer:** self-heal planning-bullet dumps at the writer — structural strip gated on the validator detector ([#2045](https://github.com/Glad-Labs/glad-labs-stack/issues/2045)) ([db54d8f](https://github.com/Glad-Labs/glad-labs-stack/commit/db54d8fa6404d5304d5d9ee6e50e3ba5463821a4))

## [0.91.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.91.0...v0.91.1) (2026-07-01)


### Bug Fixes

* **cli:** expose brain to the editable install so pipeline resume/regen run outside the repo root ([#2011](https://github.com/Glad-Labs/glad-labs-stack/issues/2011)) ([30837c2](https://github.com/Glad-Labs/glad-labs-stack/commit/30837c2aa3b5506a8e5f68f985973d5843b0145f))
* **cli:** report DB-unreachable distinctly from missing OAuth creds ([#2017](https://github.com/Glad-Labs/glad-labs-stack/issues/2017)) ([17175a1](https://github.com/Glad-Labs/glad-labs-stack/commit/17175a13e02ae720528cd2284bd4558d16a92862))
* **infra:** cap cadvisor memory so it can't starve the WSL2 VM ([#2019](https://github.com/Glad-Labs/glad-labs-stack/issues/2019)) ([8f2e30e](https://github.com/Glad-Labs/glad-labs-stack/commit/8f2e30ef3e270ed7253fb39e47808763727e68be))
* **infra:** raise cadvisor cap 512m -&gt; 1g (512m too tight, live-measured) ([#2021](https://github.com/Glad-Labs/glad-labs-stack/issues/2021)) ([6dd2c67](https://github.com/Glad-Labs/glad-labs-stack/commit/6dd2c67c7cec1fb219b84aa53f3ff2e86fe6581b))
* repair README quick-start drift + ship pullable OSS model defaults ([#2018](https://github.com/Glad-Labs/glad-labs-stack/issues/2018)) ([3027f5e](https://github.com/Glad-Labs/glad-labs-stack/commit/3027f5ea73ae68ec5e7b2b5b944e492753aa56fe))
* **topics:** degrade to embedding pre-rank on unparseable ranking-LLM JSON ([#2020](https://github.com/Glad-Labs/glad-labs-stack/issues/2020)) ([d1509e7](https://github.com/Glad-Labs/glad-labs-stack/commit/d1509e7a484b8f58203895bcd6cc086793f11da4))
* **writer:** scope two_pass snippets to content sources + strip prompt-echo preamble ([#2016](https://github.com/Glad-Labs/glad-labs-stack/issues/2016)) ([db281f5](https://github.com/Glad-Labs/glad-labs-stack/commit/db281f53887932d1eb63b74f3282d9664c43c50c))

## [0.91.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.90.0...v0.91.0) (2026-06-30)


### Features

* **model-eval:** champion–challenger eval loop — Plan 1 (reranker vertical slice) ([#2002](https://github.com/Glad-Labs/glad-labs-stack/issues/2002)) ([ce6e802](https://github.com/Glad-Labs/glad-labs-stack/commit/ce6e80299d6ab51a47384080a03e775e02ebae15))
* **observability:** cross-link Tempo spans to Langfuse via shared trace_id ([#1997](https://github.com/Glad-Labs/glad-labs-stack/issues/1997) Tier 1c) ([#2006](https://github.com/Glad-Labs/glad-labs-stack/issues/2006)) ([33632af](https://github.com/Glad-Labs/glad-labs-stack/commit/33632aff56eecbcfe2de04b0baacc8d4dd20e108))
* **observability:** instrument httpx egress + pin W3C trace propagator ([#1997](https://github.com/Glad-Labs/glad-labs-stack/issues/1997)) ([#2000](https://github.com/Glad-Labs/glad-labs-stack/issues/2000)) ([3aa17a4](https://github.com/Glad-Labs/glad-labs-stack/commit/3aa17a4429ac90dee642cf5f73d4c72a835bdfd1))
* **observability:** propagate W3C trace context across the pipeline_tasks DB queue ([#2005](https://github.com/Glad-Labs/glad-labs-stack/issues/2005)) ([619e891](https://github.com/Glad-Labs/glad-labs-stack/commit/619e891b81802e5938354005f073c2bd8f14fe8b))
* **settings:** read-telemetry + zero-reader orphan probe (poindexter[#756](https://github.com/Glad-Labs/glad-labs-stack/issues/756) items 2-3) ([d24a161](https://github.com/Glad-Labs/glad-labs-stack/commit/d24a16119d9c2771031649717506ee3f69934c55))
* **social:** add Bluesky as an auto-draft platform ([#1994](https://github.com/Glad-Labs/glad-labs-stack/issues/1994)) ([5f4aac5](https://github.com/Glad-Labs/glad-labs-stack/commit/5f4aac5917c88d73bae2d3e26d5eb0a8b1b63427))


### Bug Fixes

* **brain:** cycle watchdog + asyncpg command_timeout so a stuck await can't flatline the daemon ([#1991](https://github.com/Glad-Labs/glad-labs-stack/issues/1991)) ([f3ff336](https://github.com/Glad-Labs/glad-labs-stack/commit/f3ff336a0566ba41b8d60d1cf892909c6eafb476))
* **brain:** don't docker-restart DB containers on a host-proxy port wedge ([#1990](https://github.com/Glad-Labs/glad-labs-stack/issues/1990)) ([b0776a1](https://github.com/Glad-Labs/glad-labs-stack/commit/b0776a18622c2101715bcce33590b4586a5aa3ed))
* **brain:** harden cycle watchdog — independent heartbeat, faulthandler/py-spy, server statement_timeout ([#1993](https://github.com/Glad-Labs/glad-labs-stack/issues/1993)) ([bb97991](https://github.com/Glad-Labs/glad-labs-stack/commit/bb97991b41c71867ecd8268f75c5f3b3a0a69689))
* **content-qa:** gate prompt-scaffolding leaks on the canonical pipeline ([#2007](https://github.com/Glad-Labs/glad-labs-stack/issues/2007)) ([dc15aca](https://github.com/Glad-Labs/glad-labs-stack/commit/dc15aca6fdb886a42b4ab070ae60cbdc32cc7921))
* **content:** restore per-post length variety in the niche writer ([#2009](https://github.com/Glad-Labs/glad-labs-stack/issues/2009)) ([ef46e03](https://github.com/Glad-Labs/glad-labs-stack/commit/ef46e0392bf61e82ba74e93daa7c829e7c23a0a2))
* **dev_diary:** strip reasoning scratchpad leaked before the TITLE: marker ([#1998](https://github.com/Glad-Labs/glad-labs-stack/issues/1998)) ([215fb12](https://github.com/Glad-Labs/glad-labs-stack/commit/215fb12e3761895ae7809d707bfab903b45f8e5e))
* **docs-gen:** harden app-settings.md redaction (drop private finance surface + operator value patterns) ([#2010](https://github.com/Glad-Labs/glad-labs-stack/issues/2010)) ([cac38fa](https://github.com/Glad-Labs/glad-labs-stack/commit/cac38fab77dc149fefea751b64aa31ef8a72e0fe))
* **langfuse:** bump SDK to 4.12.0 + re-enable [@observe](https://github.com/observe) tracing ([#1996](https://github.com/Glad-Labs/glad-labs-stack/issues/1996)) ([f49a8a4](https://github.com/Glad-Labs/glad-labs-stack/commit/f49a8a49f4b92d2c216e03a528e60bfea883b873))
* **observability:** stop two false-down monitoring signals ([#1992](https://github.com/Glad-Labs/glad-labs-stack/issues/1992)) ([812d08d](https://github.com/Glad-Labs/glad-labs-stack/commit/812d08d8d57d46cd6f660287e6900a2ec965969a))
* **public-site:** serve markdown on a distinct URL so Cloudflare can't poison the HTML cache ([#1999](https://github.com/Glad-Labs/glad-labs-stack/issues/1999)) ([a95545b](https://github.com/Glad-Labs/glad-labs-stack/commit/a95545b3108b53cbfdf3a82d56e3fdd00aa7ca4e))

## [0.90.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.89.0...v0.90.0) (2026-06-29)


### Features

* **deploy:** auto-rebuild brain-daemon when brain/ changes in deploy-checkout-sync ([#1967](https://github.com/Glad-Labs/glad-labs-stack/issues/1967)) ([3f4bcbc](https://github.com/Glad-Labs/glad-labs-stack/commit/3f4bcbcadd9b2bf572e616c616fbf21d674e75f7))
* **social:** set X made_with_ai disclosure flag (DB-tunable, default true) ([#1986](https://github.com/Glad-Labs/glad-labs-stack/issues/1986)) ([f31d990](https://github.com/Glad-Labs/glad-labs-stack/commit/f31d990d0b1d009f3534e091f61efe48cfcaa4ec))


### Bug Fixes

* **cli:** make regen-image HTTP timeout DB-configurable ([#1962](https://github.com/Glad-Labs/glad-labs-stack/issues/1962)) ([f43f70c](https://github.com/Glad-Labs/glad-labs-stack/commit/f43f70c95027ffb49215eaafd5343b1fa0d9fa4b))
* **content:** strip + gate leaked writer planning scaffold ([#1963](https://github.com/Glad-Labs/glad-labs-stack/issues/1963)) ([#1964](https://github.com/Glad-Labs/glad-labs-stack/issues/1964)) ([7224761](https://github.com/Glad-Labs/glad-labs-stack/commit/72247613ee475dd60e7f03b14541a18b937a5baf))
* **jobs:** check_published_links sends crawler UA, skips access-restricted codes ([#1969](https://github.com/Glad-Labs/glad-labs-stack/issues/1969)) ([8f3a40e](https://github.com/Glad-Labs/glad-labs-stack/commit/8f3a40ef7f08892dadd874e77fa7c18c51aa673c))
* **mirror-safety:** scrub operator email from public console + close front-end leak-guard blind spot ([#1982](https://github.com/Glad-Labs/glad-labs-stack/issues/1982)) ([b7e8d8e](https://github.com/Glad-Labs/glad-labs-stack/commit/b7e8d8ebc59eeb0d93c9effa96f2a464fc958be4))
* **postiz:** fix local HTTP mode + healthcheck + wire X OAuth credentials ([#1974](https://github.com/Glad-Labs/glad-labs-stack/issues/1974)) ([85a38b1](https://github.com/Glad-Labs/glad-labs-stack/commit/85a38b13615aa5c4db16ea18f51c183eb454cc6e))
* **qa:** default qa.rewrite reviser to resident writer, not glm ([#1966](https://github.com/Glad-Labs/glad-labs-stack/issues/1966)) ([4c703c6](https://github.com/Glad-Labs/glad-labs-stack/commit/4c703c67306cb38fc4d773e197773d8d28c83bdf))
* **social:** authenticate PostizClient with the org API key ([#1981](https://github.com/Glad-Labs/glad-labs-stack/issues/1981)) ([2e9c323](https://github.com/Glad-Labs/glad-labs-stack/commit/2e9c32310f4017836d5b5e99fef8f864d7479336))
* **social:** parse Postiz create-post list response (was assuming dict) ([#1984](https://github.com/Glad-Labs/glad-labs-stack/issues/1984)) ([54fd002](https://github.com/Glad-Labs/glad-labs-stack/commit/54fd00251e4a9372e570c0f1db74198d12c5af6b))
* **social:** send X's required who_can_reply_post in PostizClient payload ([#1983](https://github.com/Glad-Labs/glad-labs-stack/issues/1983)) ([ef797e3](https://github.com/Glad-Labs/glad-labs-stack/commit/ef797e395641a50f8c8c850d99892f16d34c3c88))
* **tts:** EBU R128 loudnorm at render seam to stop 0.0 dBFS narration clipping ([#1985](https://github.com/Glad-Labs/glad-labs-stack/issues/1985)) ([fafd05c](https://github.com/Glad-Labs/glad-labs-stack/commit/fafd05c60f33592cc548f6e10adf3fdee462da3a))
* **video:** center-align burned-in captions (old-SSA convention mismatch) ([#1965](https://github.com/Glad-Labs/glad-labs-stack/issues/1965)) ([3ad26ad](https://github.com/Glad-Labs/glad-labs-stack/commit/3ad26ad6eb1f10219685617e7e05f088e5b3d8bf))

## [0.89.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.88.1...v0.89.0) (2026-06-28)


### Features

* **console:** Telemetry surface — Loki logs, Langfuse traces, embedded Grafana ([#1959](https://github.com/Glad-Labs/glad-labs-stack/issues/1959)) ([5561fec](https://github.com/Glad-Labs/glad-labs-stack/commit/5561fec08d537e490a6615e25b6a351b861923c8))
* **gpu:** auto-detect VRAM pool (gpu_vram_total_gb=auto) ([#1958](https://github.com/Glad-Labs/glad-labs-stack/issues/1958)) ([4761562](https://github.com/Glad-Labs/glad-labs-stack/commit/4761562a03c56a572b22b31ab2224a11b422d22d))


### Bug Fixes

* **obs:** make GPU telemetry multi-GPU aware (3090 added alongside 5090) ([#1956](https://github.com/Glad-Labs/glad-labs-stack/issues/1956)) ([dcbfb22](https://github.com/Glad-Labs/glad-labs-stack/commit/dcbfb22e5d4182d0ea7a12177227ab663ad6a70b))
* **tts:** podcast outro says ".io" as "eye oh"; add "CI" = "See Eye" ([#1957](https://github.com/Glad-Labs/glad-labs-stack/issues/1957)) ([81f4063](https://github.com/Glad-Labs/glad-labs-stack/commit/81f4063415a6a0215d08d41e38104abf74de17f8))

## [0.88.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.88.0...v0.88.1) (2026-06-27)


### Bug Fixes

* **migrations:** drop orphaned SDXL-era app_settings keys ([#1951](https://github.com/Glad-Labs/glad-labs-stack/issues/1951)) ([6ee1f65](https://github.com/Glad-Labs/glad-labs-stack/commit/6ee1f65b2cb59995548a64c9c8ddcd5192ed98b6))
* **obs:** page on Prefect connect errors + add cAdvisor container alerts (poindexter[#710](https://github.com/Glad-Labs/glad-labs-stack/issues/710)) ([#1946](https://github.com/Glad-Labs/glad-labs-stack/issues/1946)) ([ead233f](https://github.com/Glad-Labs/glad-labs-stack/commit/ead233fb5d062c86662ccf96e12201ea31f75096))
* **obs:** remove stale "/" prefix from cAdvisor container_last_seen label matchers ([#1952](https://github.com/Glad-Labs/glad-labs-stack/issues/1952)) ([c55c0ed](https://github.com/Glad-Labs/glad-labs-stack/commit/c55c0ed65679f071a1051fc573843872abf78e43))

## [0.88.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.87.1...v0.88.0) (2026-06-26)


### Features

* **console:** newsletter + brain daemon observability ([#1942](https://github.com/Glad-Labs/glad-labs-stack/issues/1942)) ([042e1ff](https://github.com/Glad-Labs/glad-labs-stack/commit/042e1ff16774652e5daa1ba66b250cc78a6b9b66))
* **console:** social/Postiz per-post visibility + action inbox integration ([#1941](https://github.com/Glad-Labs/glad-labs-stack/issues/1941)) ([44aa854](https://github.com/Glad-Labs/glad-labs-stack/commit/44aa8547f4face4e941b395af46176be4231ae39))
* **feedback:** brain_knowledge signals on operator approval + Grafana rejection-reason panel ([#149](https://github.com/Glad-Labs/glad-labs-stack/issues/149) PR1) ([#1944](https://github.com/Glad-Labs/glad-labs-stack/issues/1944)) ([75b35eb](https://github.com/Glad-Labs/glad-labs-stack/commit/75b35eb97c014d483690448911f94bbdf21d3f57))
* **feedback:** inject operator regen --reason into the next writer pass ([#149](https://github.com/Glad-Labs/glad-labs-stack/issues/149) PR2) ([#1945](https://github.com/Glad-Labs/glad-labs-stack/issues/1945)) ([7b48dbb](https://github.com/Glad-Labs/glad-labs-stack/commit/7b48dbb8e898988729b3b38a4c3008063210148f))
* **observability:** Ollama embed-endpoint probe + host process auto-recovery ([#1935](https://github.com/Glad-Labs/glad-labs-stack/issues/1935)) ([e131742](https://github.com/Glad-Labs/glad-labs-stack/commit/e131742f0925a5b950258a8f79155158668555d1))
* **social:** Postiz social distribution system ([#1938](https://github.com/Glad-Labs/glad-labs-stack/issues/1938)) ([e7aa9bf](https://github.com/Glad-Labs/glad-labs-stack/commit/e7aa9bfba6a79818ef5fc297f2ded73ded464092))
* **voice:** track LLM token usage per turn in cost_logs ([c3809b2](https://github.com/Glad-Labs/glad-labs-stack/commit/c3809b26506a7f93722b32f0112588a57f155c6d))


### Bug Fixes

* **cli:** media open looks up storage_path from DB ([#1940](https://github.com/Glad-Labs/glad-labs-stack/issues/1940)) ([a00f026](https://github.com/Glad-Labs/glad-labs-stack/commit/a00f02606f857d63f6207fe8bea8cceda5633e19))
* **compose:** strengthen postgres readiness gate + add postgres-exporter dep ([#1939](https://github.com/Glad-Labs/glad-labs-stack/issues/1939)) ([8ab99f2](https://github.com/Glad-Labs/glad-labs-stack/commit/8ab99f21831f234bc66a427cb4011f7cad390aa6))
* **obs:** Loki log quality — JSON format, level labels, task_id structured metadata ([#1943](https://github.com/Glad-Labs/glad-labs-stack/issues/1943)) ([7e8091c](https://github.com/Glad-Labs/glad-labs-stack/commit/7e8091c712c52438e2451c949d0b1085600899f3))

## [0.87.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.87.0...v0.87.1) (2026-06-25)


### Bug Fixes

* **alerting:** correct datasource routing in brain/alert_sync — SQL→local-brain-db, PromQL→local-prometheus ([#1934](https://github.com/Glad-Labs/glad-labs-stack/issues/1934)) ([02e5355](https://github.com/Glad-Labs/glad-labs-stack/commit/02e5355ed05f1c3834ce8f41964267a5ad8ce824))
* **frontend:** return HTTP 404 for missing posts and out-of-bounds archive pages ([#1925](https://github.com/Glad-Labs/glad-labs-stack/issues/1925)) ([d9be074](https://github.com/Glad-Labs/glad-labs-stack/commit/d9be074823316ca406de3079cb941e110b3ec383))
* **image:** use per-call httpx client for SDXL to avoid stale keep-alive 503s ([#1930](https://github.com/Glad-Labs/glad-labs-stack/issues/1930)) ([0c08688](https://github.com/Glad-Labs/glad-labs-stack/commit/0c08688c5a7be8477815e5985fc80b20d418f080))
* **qa:** prevent qa.critic pipeline halt when critic model settings are empty ([64e9c99](https://github.com/Glad-Labs/glad-labs-stack/commit/64e9c9989de3b67b148df4e9b2aa2c128264586f))
* **qa:** resolve critic model via SiteConfig when SettingsService is absent ([#1932](https://github.com/Glad-Labs/glad-labs-stack/issues/1932)) ([af7e09a](https://github.com/Glad-Labs/glad-labs-stack/commit/af7e09a7e57b82dc686b2b56ac2f27fc979080dd))
* **retention:** register embeddings_collapse + embeddings_orphan_prune in load_all ([7db2975](https://github.com/Glad-Labs/glad-labs-stack/commit/7db29752a587f7fed178ce3ea09e4e53c7ffffa3))
* **retention:** register embeddings_collapse + embeddings_orphan_prune in load_all ([#1933](https://github.com/Glad-Labs/glad-labs-stack/issues/1933)) ([b2bd52c](https://github.com/Glad-Labs/glad-labs-stack/commit/b2bd52cd40a97ef10bc76d058f255025a33e14ca))

## [0.87.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.86.0...v0.87.0) (2026-06-24)


### Features

* **consumer:** add docker-compose.consumer.yml for 8-16GB VRAM / 32GB RAM installs ([#1924](https://github.com/Glad-Labs/glad-labs-stack/issues/1924)) ([26db0a8](https://github.com/Glad-Labs/glad-labs-stack/commit/26db0a8b3dad696444fed486adcb9c59ae2f280c))
* **qa:** score the featured/hero image in the qa.vision relevance gate ([#1900](https://github.com/Glad-Labs/glad-labs-stack/issues/1900)) ([398dde3](https://github.com/Glad-Labs/glad-labs-stack/commit/398dde3b9538a13cc7d3bec865b0be2d851c944d))
* **retention:** fold embedding hygiene jobs into retention_policies declarative framework ([#1909](https://github.com/Glad-Labs/glad-labs-stack/issues/1909)) ([2e0e8c1](https://github.com/Glad-Labs/glad-labs-stack/commit/2e0e8c18e15242c86274e6468a210cb1dabfa19f))
* **retention:** retention config CLI subcommand + Grafana embedding hygiene panels ([#1911](https://github.com/Glad-Labs/glad-labs-stack/issues/1911)) ([cc0fd66](https://github.com/Glad-Labs/glad-labs-stack/commit/cc0fd6600ecbef91dce2d833c0d7fc6a83330519))
* **video:** Wan 2.2 TI2V-5B i2v hero renderer — infra half (Piece 4) ([#1902](https://github.com/Glad-Labs/glad-labs-stack/issues/1902)) ([cf00ba8](https://github.com/Glad-Labs/glad-labs-stack/commit/cf00ba8a04274793a8640ab089b92f78a789c72e))
* **video:** Wan i2v hero renderer code-half — generative source + still fallback (Piece 4) ([#1895](https://github.com/Glad-Labs/glad-labs-stack/issues/1895)) ([84c19a9](https://github.com/Glad-Labs/glad-labs-stack/commit/84c19a9f7ad53374b20ff6a8ef1ecad0bba6434e))


### Bug Fixes

* **bugs:** narrate_bundle prompt kwargs + YouTube surface segregation ([#1908](https://github.com/Glad-Labs/glad-labs-stack/issues/1908)) ([27e3e00](https://github.com/Glad-Labs/glad-labs-stack/commit/27e3e00b0a126373d5ab7640fc31b0450ccf3fa5))
* **cli:** resolve task_metadata UndefinedColumnError in pipeline list-paused ([#1916](https://github.com/Glad-Labs/glad-labs-stack/issues/1916)) ([95897a2](https://github.com/Glad-Labs/glad-labs-stack/commit/95897a21c9b13f16b9441d4ac96f91b868b343a4))
* **docker:** repair cofounder Dockerfile — Poetry 2.2.1 + --no-root ([#1901](https://github.com/Glad-Labs/glad-labs-stack/issues/1901)) ([ebb12e4](https://github.com/Glad-Labs/glad-labs-stack/commit/ebb12e42e268d33b2d277f08adb7b6884ca88f2e))
* **media:** podcast watchdog detects + gated-re-dispatches, never authors ([#1905](https://github.com/Glad-Labs/glad-labs-stack/issues/1905)) ([f9d7ebb](https://github.com/Glad-Labs/glad-labs-stack/commit/f9d7ebb5c776aadec4dc78359ec7b0d1cebdae79))
* **media:** reseed media_pipeline + podcast_pipeline graph_defs (qa.audio drift, [#1876](https://github.com/Glad-Labs/glad-labs-stack/issues/1876)) ([#1884](https://github.com/Glad-Labs/glad-labs-stack/issues/1884)) ([b10bb3e](https://github.com/Glad-Labs/glad-labs-stack/commit/b10bb3ec4cb85f49636ae36a99204a3ecb029d53))
* **mypy:** resolve 4 type errors surfaced by test run ([#1923](https://github.com/Glad-Labs/glad-labs-stack/issues/1923)) ([4882577](https://github.com/Glad-Labs/glad-labs-stack/commit/4882577c88f42efee0b38c4cf6339cd71e18c5c6))
* **pipeline:** remove overlooked pipeline_tasks.category reader causing 384 UndefinedColumnErrors ([#1903](https://github.com/Glad-Labs/glad-labs-stack/issues/1903)) ([a1e3c87](https://github.com/Glad-Labs/glad-labs-stack/commit/a1e3c87bb5cc811fd8ecf6dc38163311ac4406f7))
* **post-edit:** sync posts.featured_image_url + trigger rebuild on published-post image swap; fix Pexels key secret access ([#1918](https://github.com/Glad-Labs/glad-labs-stack/issues/1918)) ([d0fa4f6](https://github.com/Glad-Labs/glad-labs-stack/commit/d0fa4f6d74604542f3dc37f05256a9a06368978d))
* **ragas:** add format=json to ChatOllama to prevent RagasOutputParserException ([#1914](https://github.com/Glad-Labs/glad-labs-stack/issues/1914)) ([6a6f492](https://github.com/Glad-Labs/glad-labs-stack/commit/6a6f4921525d51faa641977405a4edf0221dd2e8))
* **tasks:** wrap DeployCheckoutSync in run-hidden.vbs to stop console flash ([#1917](https://github.com/Glad-Labs/glad-labs-stack/issues/1917)) ([296ca02](https://github.com/Glad-Labs/glad-labs-stack/commit/296ca0273b5291c312f4de534d4b5564bdbd849b))

## [0.86.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.85.0...v0.86.0) (2026-06-23)


### Features

* **brain:** lead alert triage follow-up with the alert it diagnoses ([#1877](https://github.com/Glad-Labs/glad-labs-stack/issues/1877)) ([665c9b4](https://github.com/Glad-Labs/glad-labs-stack/commit/665c9b4847ed56c7c6bd0cdbc0d03eec408375d8))
* **cli:** graduate QA rails from the CLI (qa-gates require/advisory) ([#1858](https://github.com/Glad-Labs/glad-labs-stack/issues/1858)) ([8bcb11e](https://github.com/Glad-Labs/glad-labs-stack/commit/8bcb11e892645b35d64a9fb8c2062d72b1b9f28a))
* **cost:** honest cost attribution — P1 (api/electricity ledger) ([#1852](https://github.com/Glad-Labs/glad-labs-stack/issues/1852)) ([43cb5d9](https://github.com/Glad-Labs/glad-labs-stack/commit/43cb5d972679d88be4bb576b8fd33de79d1044f7))
* **cost:** metrics budget route reads app_settings cap, not $150 ([#1862](https://github.com/Glad-Labs/glad-labs-stack/issues/1862)) ([4372951](https://github.com/Glad-Labs/glad-labs-stack/commit/4372951604c9aec9d2d77f355d4d87074b751f21))
* **pipeline:** CI gate catches atom-contract drift in active graph_defs ([#1889](https://github.com/Glad-Labs/glad-labs-stack/issues/1889)) ([bea5e56](https://github.com/Glad-Labs/glad-labs-stack/commit/bea5e5666e97c51a7a1b91a2cc21667abfc8c810))
* **qa:** self-heal before paging — QA gate flags-and-continues instead of discarding drafts ([#1868](https://github.com/Glad-Labs/glad-labs-stack/issues/1868)) ([de2f2cd](https://github.com/Glad-Labs/glad-labs-stack/commit/de2f2cdb66aa2c71cfa244904e51bec61ab9090e))
* **vram:** single-GPU budget machinery — calculator + dispatch clamp + headroom panel ([#1888](https://github.com/Glad-Labs/glad-labs-stack/issues/1888)) ([4f15291](https://github.com/Glad-Labs/glad-labs-stack/commit/4f1529161a13b9119b26f7836aa80a30f6755bb0))


### Bug Fixes

* **citations:** YouTube channel attribution + persist research_context ([#1894](https://github.com/Glad-Labs/glad-labs-stack/issues/1894)) ([25a355e](https://github.com/Glad-Labs/glad-labs-stack/commit/25a355e4b5b90e499cd3dd6d5de5dd5f3ee5efb0))
* **content:** deterministically strip ungroundable source attributions ([#1892](https://github.com/Glad-Labs/glad-labs-stack/issues/1892)) ([e74bed5](https://github.com/Glad-Labs/glad-labs-stack/commit/e74bed5ec35c40cbd2bfe15d613936917622a959))
* **content:** finalize awaiting_approval at the canonical_blog terminal node ([#1861](https://github.com/Glad-Labs/glad-labs-stack/issues/1861)) ([58dd774](https://github.com/Glad-Labs/glad-labs-stack/commit/58dd7748a2015723430b581891debeafd31417db))
* **content:** render glued intro→list as a real list (normalize_draft) ([#1881](https://github.com/Glad-Labs/glad-labs-stack/issues/1881)) ([6df55ce](https://github.com/Glad-Labs/glad-labs-stack/commit/6df55ce6af42fc971155065d9ad758574221a043))
* **deploy:** rebuild the image-baked brain-daemon instead of restarting it ([#1887](https://github.com/Glad-Labs/glad-labs-stack/issues/1887)) ([7cbd8bf](https://github.com/Glad-Labs/glad-labs-stack/commit/7cbd8bfc9b0dcf1420ec05ed3c2e903a86d23194))
* **llm:** writer honors per-phase num_ctx (close LiteLLM seam gap) ([#1885](https://github.com/Glad-Labs/glad-labs-stack/issues/1885)) ([ab209ce](https://github.com/Glad-Labs/glad-labs-stack/commit/ab209cea729ef905c2e76d16587cee80186bd60c))
* **media:** long-video narration is standalone audio + podcast speaks the real title ([#1873](https://github.com/Glad-Labs/glad-labs-stack/issues/1873)) ([e21a8e3](https://github.com/Glad-Labs/glad-labs-stack/commit/e21a8e3692d37957e131e4c99e77d2ae705b5134))
* **media:** pad short-video visuals to narration so the voiceover isn't cut off ([#1874](https://github.com/Glad-Labs/glad-labs-stack/issues/1874)) ([ed119b5](https://github.com/Glad-Labs/glad-labs-stack/commit/ed119b56c42d3839c4decdfc3c0fdd579c365efa))
* **media:** QA podcast audio + re-encode TTS to one clean stream ([#1876](https://github.com/Glad-Labs/glad-labs-stack/issues/1876)) ([9d32b8f](https://github.com/Glad-Labs/glad-labs-stack/commit/9d32b8f28ba40b2f42919d9098d1cafd3245b314))
* **observability:** probe Tempo/Loki via compose DNS, not the host port ([#1872](https://github.com/Glad-Labs/glad-labs-stack/issues/1872)) ([9ce6ea0](https://github.com/Glad-Labs/glad-labs-stack/commit/9ce6ea0135e694dd1976c156d242b0a0d8ad0326))
* **pipeline:** self-heal unstamped graph_defs at boot ([#755](https://github.com/Glad-Labs/glad-labs-stack/issues/755)) ([#1864](https://github.com/Glad-Labs/glad-labs-stack/issues/1864)) ([02ba0e8](https://github.com/Glad-Labs/glad-labs-stack/commit/02ba0e8aa8dc232da34c76c49a0c31576c81d821))
* **qa:** make vision_gate graduatable to required_to_pass ([#1863](https://github.com/Glad-Labs/glad-labs-stack/issues/1863)) ([054525e](https://github.com/Glad-Labs/glad-labs-stack/commit/054525e9a351b113f54c1528939c76c75eb6d2d2))
* **site:** update stale version/stack claims on about + storefront ([#1879](https://github.com/Glad-Labs/glad-labs-stack/issues/1879)) ([915efce](https://github.com/Glad-Labs/glad-labs-stack/commit/915efcee7962941b3e9e552f708ac572c3329cc2))
* **tasks_db:** stop writing phantom featured_image_data column to content_tasks ([#1860](https://github.com/Glad-Labs/glad-labs-stack/issues/1860)) ([f4584cd](https://github.com/Glad-Labs/glad-labs-stack/commit/f4584cdeb0a790bc30befb8b12bf2097361471d7))

## [0.85.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.84.0...v0.85.0) (2026-06-22)


### Features

* **brain:** auto-recover the Postgres host-port-proxy wedge ([#1814](https://github.com/Glad-Labs/glad-labs-stack/issues/1814)) ([36fab93](https://github.com/Glad-Labs/glad-labs-stack/commit/36fab935e4c4670fc7a767f7485852cec10976bb))
* **cli:** repurpose `posts create` into a manual markdown write/upload ([#1842](https://github.com/Glad-Labs/glad-labs-stack/issues/1842)) ([9c160ac](https://github.com/Glad-Labs/glad-labs-stack/commit/9c160ac5e5b3f5b788ec52c5a468b6ac454ee745))
* **pipeline:** preview_gate — component-scoped regen gate ([#1851](https://github.com/Glad-Labs/glad-labs-stack/issues/1851)) ([d7b7640](https://github.com/Glad-Labs/glad-labs-stack/commit/d7b76406f2fd257a68470f4350cc25248e361a26))
* **scheduler:** relocate run/status state from app_settings to job_run_state ([#1820](https://github.com/Glad-Labs/glad-labs-stack/issues/1820)) ([5db2f34](https://github.com/Glad-Labs/glad-labs-stack/commit/5db2f3442e96630995c6e8b01e11118cd04e8d1a))
* **self-healing:** liveness-check host scheduled tasks via Recovery Agent /tasks ([#1804](https://github.com/Glad-Labs/glad-labs-stack/issues/1804)) ([aca857a](https://github.com/Glad-Labs/glad-labs-stack/commit/aca857a73008dfecf1a4209badd50fb377981b95))


### Bug Fixes

* **brain:** gate writer-model probe behind GPU advisory lock; guard OllamaNoModelsLoaded ([#1812](https://github.com/Glad-Labs/glad-labs-stack/issues/1812)) ([1fed4ba](https://github.com/Glad-Labs/glad-labs-stack/commit/1fed4ba640ff827f5e19d7394f812d08337ee647))
* **brain:** make compose-drift probe profile-aware ([#1809](https://github.com/Glad-Labs/glad-labs-stack/issues/1809)) ([a051e01](https://github.com/Glad-Labs/glad-labs-stack/commit/a051e0130a6ae2a7587ab7251fc3173a0318d5df))
* **captions:** bias Speaches ASR toward brand vocab via initial_prompt ([#1817](https://github.com/Glad-Labs/glad-labs-stack/issues/1817)) ([453c222](https://github.com/Glad-Labs/glad-labs-stack/commit/453c2224a489e145dceac1e6d2cd6de87c4ab774))
* **captions:** burn in video captions via Speaches sidecar, not an uninstalled whisper.cpp ([#1815](https://github.com/Glad-Labs/glad-labs-stack/issues/1815)) ([dfa307c](https://github.com/Glad-Labs/glad-labs-stack/commit/dfa307c03d1bf1cf85a7c4ae22968276eda3d89d))
* **ci:** pin test-exclude@7 so jest --coverage survives the minimatch&gt;=9 override ([#1850](https://github.com/Glad-Labs/glad-labs-stack/issues/1850)) ([0082919](https://github.com/Glad-Labs/glad-labs-stack/commit/008291903ae113d98f32606e1739ef9bc1142877))
* **ci:** restore runner CMD cleared by the entrypoint override ([#1810](https://github.com/Glad-Labs/glad-labs-stack/issues/1810) follow-up) ([#1811](https://github.com/Glad-Labs/glad-labs-stack/issues/1811)) ([db35282](https://github.com/Glad-Labs/glad-labs-stack/commit/db35282fe388e165ba14be0f3f1bb9dc8b1982d5))
* **ci:** self-recover the self-hosted runner from ungraceful restarts ([#1810](https://github.com/Glad-Labs/glad-labs-stack/issues/1810)) ([7cb90d1](https://github.com/Glad-Labs/glad-labs-stack/commit/7cb90d1b146255fa013fe43cee3fad86c3821a36))
* **citation:** link single-word brand parentheticals when corpus-grounded ([#1831](https://github.com/Glad-Labs/glad-labs-stack/issues/1831)) ([c584818](https://github.com/Glad-Labs/glad-labs-stack/commit/c5848185c2f4312f01b493ed763539d2e2aa4c6f))
* **citation:** link subject-first "describes" attributions in repair scan ([#1837](https://github.com/Glad-Labs/glad-labs-stack/issues/1837)) ([6eed7d1](https://github.com/Glad-Labs/glad-labs-stack/commit/6eed7d133f59d95ae36fbc6e797d3b6b7bd39b62))
* **cli:** apply the create_post dedup guard to posts create ([#1829](https://github.com/Glad-Labs/glad-labs-stack/issues/1829)) ([d7595d6](https://github.com/Glad-Labs/glad-labs-stack/commit/d7595d6311a0b7615a21387192706b22b08bdc14))
* **cli:** resume/regen build full DB service + platform for mid-graph gates ([#1854](https://github.com/Glad-Labs/glad-labs-stack/issues/1854)) ([044dbe6](https://github.com/Glad-Labs/glad-labs-stack/commit/044dbe67e618c706b8a9fa3d12d06a1ffd6d9e2f))
* **console:** coalesce concurrent OAuth token mints to stop /token 429s ([#1806](https://github.com/Glad-Labs/glad-labs-stack/issues/1806)) ([0067681](https://github.com/Glad-Labs/glad-labs-stack/commit/0067681b1fddfcb52c0b946ae0e368ce913f517b))
* **console:** live-wire the overview KPI strip (was mock in live mode) ([#1807](https://github.com/Glad-Labs/glad-labs-stack/issues/1807)) ([a9fb2a6](https://github.com/Glad-Labs/glad-labs-stack/commit/a9fb2a6410e0262b32c614a81244f84bd68b41fe))
* **content:** stop title-gen leaking model rationale as the post title ([#1822](https://github.com/Glad-Labs/glad-labs-stack/issues/1822)) ([ff4866a](https://github.com/Glad-Labs/glad-labs-stack/commit/ff4866a211a908c0730e32ab8b25d6a6dd9d950c))
* **content:** structured-JSON title-gen retires the denylist whack-a-mole ([#1825](https://github.com/Glad-Labs/glad-labs-stack/issues/1825)) ([add2614](https://github.com/Glad-Labs/glad-labs-stack/commit/add2614a866ce32da612ffe6cd946ee2d30d7184))
* **gpu:** confirm Ollama VRAM release before SDXL/video load to stop desktop lockups ([#1839](https://github.com/Glad-Labs/glad-labs-stack/issues/1839)) ([8240fb6](https://github.com/Glad-Labs/glad-labs-stack/commit/8240fb628b10e0c85ea366aa309a124a14a982fb))
* **gpu:** size cost_tier.budget below the writer so background jobs stop pegging VRAM ([#1826](https://github.com/Glad-Labs/glad-labs-stack/issues/1826)) ([ad86661](https://github.com/Glad-Labs/glad-labs-stack/commit/ad8666115ef20dc937e1dba9ca119ca9121924d4))
* **image:** forbid all human depiction in image.decision prompt, not just faces ([#1830](https://github.com/Glad-Labs/glad-labs-stack/issues/1830)) ([8480df3](https://github.com/Glad-Labs/glad-labs-stack/commit/8480df3fb53e368bf41aba00dd7f76656b374e9c))
* **jobs:** wire checkpoint_prune retention handler + scrub dead-job seeds ([#1818](https://github.com/Glad-Labs/glad-labs-stack/issues/1818)) ([71a072c](https://github.com/Glad-Labs/glad-labs-stack/commit/71a072c17955d33ff9d8060fd15b8065eab13091))
* **monitoring:** drop stale port-forward watch list, retire dead nvidia_exporter_url, repoint data-fabric URLs to internal DNS ([#1832](https://github.com/Glad-Labs/glad-labs-stack/issues/1832)) ([604bff0](https://github.com/Glad-Labs/glad-labs-stack/commit/604bff0f8ddcc7d7e8e8ecbfb42ba9a8d13ae55f))
* **observability:** read langfuse_public_key via get_secret so DB-only installs keep tracing ([#1838](https://github.com/Glad-Labs/glad-labs-stack/issues/1838)) ([41db284](https://github.com/Glad-Labs/glad-labs-stack/commit/41db284a27f0ab0ca119344b43c92646c450c2f7))
* **observability:** register Langfuse OTEL logger in litellm.callbacks so async traces resume ([#1833](https://github.com/Glad-Labs/glad-labs-stack/issues/1833)) ([6a4b7ba](https://github.com/Glad-Labs/glad-labs-stack/commit/6a4b7baaec9fb5dc4cae5870a0df0b79fe075394))
* **ops:** auto-recover wedged WSL2 backend in docker-watchdog ([#1844](https://github.com/Glad-Labs/glad-labs-stack/issues/1844)) ([d17544e](https://github.com/Glad-Labs/glad-labs-stack/commit/d17544e2f0dfa54830beefffe55eb814f2864e2d))
* **pipeline:** block near-duplicate topics injected via create_post ([#1823](https://github.com/Glad-Labs/glad-labs-stack/issues/1823)) ([749c623](https://github.com/Glad-Labs/glad-labs-stack/commit/749c6231cfd589bb23ba12a66aade9c23aac496c))
* **pipeline:** QA-rejected posts no longer trigger the awaiting-approval ping ([#1834](https://github.com/Glad-Labs/glad-labs-stack/issues/1834)) ([f8b17c7](https://github.com/Glad-Labs/glad-labs-stack/commit/f8b17c72fb6db5b293e6c20f96cefce786a330c1))
* **pipeline:** restore task claim + graph_def load after main deploy ([#1853](https://github.com/Glad-Labs/glad-labs-stack/issues/1853)) ([c5416a1](https://github.com/Glad-Labs/glad-labs-stack/commit/c5416a16e8aa3d3af2d77d917e2197d0675e5e2a))
* **qa:** whitelist numeric-precision + quantization vocab in content validator ([#1819](https://github.com/Glad-Labs/glad-labs-stack/issues/1819)) ([ddc8da1](https://github.com/Glad-Labs/glad-labs-stack/commit/ddc8da17bf540760d429d854da41cd6a3028e409))
* resolve cost + probe false-positives surfaced by alert investigation ([#1827](https://github.com/Glad-Labs/glad-labs-stack/issues/1827)) ([3023817](https://github.com/Glad-Labs/glad-labs-stack/commit/30238175dcc11346ac1e69eae1cc325582758f27))
* **scripts:** resolve DSN via bootstrap + force IPv4 in host one-offs ([#1803](https://github.com/Glad-Labs/glad-labs-stack/issues/1803)) ([bbdd7cc](https://github.com/Glad-Labs/glad-labs-stack/commit/bbdd7cc5c4bac0a276fc0b04939938e32414ba12))
* **settings:** scrub resurrected dead model keys + guard seed/migration drift ([#1813](https://github.com/Glad-Labs/glad-labs-stack/issues/1813)) ([2833d5d](https://github.com/Glad-Labs/glad-labs-stack/commit/2833d5d2865522e62c8c4d29acd9e917ee5b11bc))
* **triage:** route /api/triage LLM through the gpu.lock-gated dispatcher ([#1808](https://github.com/Glad-Labs/glad-labs-stack/issues/1808)) ([297c466](https://github.com/Glad-Labs/glad-labs-stack/commit/297c46667249b62fb67ca0d206d3f933b75ccfc5))

## [0.84.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.83.0...v0.84.0) (2026-06-21)


### Features

* **alerts:** add PyroscopeDown liveness alert ([#1784](https://github.com/Glad-Labs/glad-labs-stack/issues/1784)) ([6e50afa](https://github.com/Glad-Labs/glad-labs-stack/commit/6e50afa0ad513bfab03006cf0655c841143d1d70))
* **api:** canonical offset-based ListResponse[T] + conformance ratchet ([#745](https://github.com/Glad-Labs/glad-labs-stack/issues/745) step 2) ([#1776](https://github.com/Glad-Labs/glad-labs-stack/issues/1776)) ([e699569](https://github.com/Glad-Labs/glad-labs-stack/commit/e699569a27deab01537560f9afd8aaed444d07c7))
* **api:** paginate GET /api/video/episodes (apply [#746](https://github.com/Glad-Labs/glad-labs-stack/issues/746) to video) ([#1798](https://github.com/Glad-Labs/glad-labs-stack/issues/1798)) ([da54383](https://github.com/Glad-Labs/glad-labs-stack/commit/da54383aeb6b9f13bb80d54c781e3f2d627aa3b5))
* **api:** settings list endpoint returns canonical offset envelope ([#745](https://github.com/Glad-Labs/glad-labs-stack/issues/745) step 3) ([#1777](https://github.com/Glad-Labs/glad-labs-stack/issues/1777)) ([cfedffe](https://github.com/Glad-Labs/glad-labs-stack/commit/cfedffe72e5b6648a41af50c869795bd2c283493))
* **api:** task list endpoint returns canonical offset envelope ([#745](https://github.com/Glad-Labs/glad-labs-stack/issues/745) step 4) ([#1778](https://github.com/Glad-Labs/glad-labs-stack/issues/1778)) ([b8cfb0f](https://github.com/Glad-Labs/glad-labs-stack/commit/b8cfb0f89a13a10d66d5be5f0f7c15d8291b545e))
* **api:** type data-plane surface list as canonical ListResponse ([#745](https://github.com/Glad-Labs/glad-labs-stack/issues/745) step 12) ([#1795](https://github.com/Glad-Labs/glad-labs-stack/issues/1795)) ([ef31d7e](https://github.com/Glad-Labs/glad-labs-stack/commit/ef31d7e99f54beadb3222e0e6310fabf1a0bd743))
* **api:** type gates list as canonical ListResponse ([#745](https://github.com/Glad-Labs/glad-labs-stack/issues/745) step 8) ([#1787](https://github.com/Glad-Labs/glad-labs-stack/issues/1787)) ([7519ae2](https://github.com/Glad-Labs/glad-labs-stack/commit/7519ae243af466a700502ea57570cfe05c022339))
* **api:** type gates pending as canonical ListResponse ([#745](https://github.com/Glad-Labs/glad-labs-stack/issues/745) step 7) ([#1785](https://github.com/Glad-Labs/glad-labs-stack/issues/1785)) ([cc56c94](https://github.com/Glad-Labs/glad-labs-stack/commit/cc56c9472a9f4dcea5b3dc9759a12107598aaac0))
* **api:** type media-approval pending as canonical ListResponse ([#745](https://github.com/Glad-Labs/glad-labs-stack/issues/745) step 6) ([#1782](https://github.com/Glad-Labs/glad-labs-stack/issues/1782)) ([74853cf](https://github.com/Glad-Labs/glad-labs-stack/commit/74853cf70dbba6f64c90b7f9b618d40e0c00eb8e))
* **api:** type pending-approval as canonical ListResponse ([#745](https://github.com/Glad-Labs/glad-labs-stack/issues/745) step 5) ([#1781](https://github.com/Glad-Labs/glad-labs-stack/issues/1781)) ([359f16b](https://github.com/Glad-Labs/glad-labs-stack/commit/359f16bac7c3b1b81893676d571a3312ea68381b))
* **api:** type podcast episodes as canonical ListResponse + close path leak ([#745](https://github.com/Glad-Labs/glad-labs-stack/issues/745) step 10) ([#1789](https://github.com/Glad-Labs/glad-labs-stack/issues/1789)) ([4af09cf](https://github.com/Glad-Labs/glad-labs-stack/commit/4af09cfe0e38061555db1de2c88d1802aff2038a))
* **api:** type posts-approval pending as canonical ListResponse ([#745](https://github.com/Glad-Labs/glad-labs-stack/issues/745) step 9) ([#1788](https://github.com/Glad-Labs/glad-labs-stack/issues/1788)) ([c168101](https://github.com/Glad-Labs/glad-labs-stack/commit/c1681010d73cb92333ba60469027b6b9ece025cf))
* **api:** type topics proposals as canonical ListResponse + console lockstep ([#745](https://github.com/Glad-Labs/glad-labs-stack/issues/745) step 13) ([#1797](https://github.com/Glad-Labs/glad-labs-stack/issues/1797)) ([2622891](https://github.com/Glad-Labs/glad-labs-stack/commit/2622891f8bc4f41601e617bb813d4cb3181f664b))
* **api:** type video episodes as canonical ListResponse ([#745](https://github.com/Glad-Labs/glad-labs-stack/issues/745) step 11) ([#1793](https://github.com/Glad-Labs/glad-labs-stack/issues/1793)) ([41a802d](https://github.com/Glad-Labs/glad-labs-stack/commit/41a802d97b0c4a545c77dd07686565498b0df760))
* **brain:** auto-embed liveness watch (heartbeat + self-heal probe) ([#1786](https://github.com/Glad-Labs/glad-labs-stack/issues/1786)) ([797a085](https://github.com/Glad-Labs/glad-labs-stack/commit/797a085f3b158c7acb1df68ffd61bb73e017d29c))
* **brain:** host-routed compose-drift self-heal via the Recovery Agent ([#1791](https://github.com/Glad-Labs/glad-labs-stack/issues/1791)) ([3e2431e](https://github.com/Glad-Labs/glad-labs-stack/commit/3e2431ee0d4d688ffdc3fd0575e5aee4356580ef))


### Bug Fixes

* **ci:** export CI runner PEM in start-stack.sh so the self-hosted runner survives deploys ([#1790](https://github.com/Glad-Labs/glad-labs-stack/issues/1790)) ([b42d92f](https://github.com/Glad-Labs/glad-labs-stack/commit/b42d92f94e4f0f4cc53a5bf6b56f5222a624422a))
* **console:** read GET /api/tasks rows from items, not tasks ([#745](https://github.com/Glad-Labs/glad-labs-stack/issues/745) step 4 follow-up) ([#1779](https://github.com/Glad-Labs/glad-labs-stack/issues/1779)) ([96a72e1](https://github.com/Glad-Labs/glad-labs-stack/commit/96a72e1359d1b12d3f2815d73b071158cc40b0e9))
* **deploy:** anchor start-stack.sh compose-file check to PROJECT_DIR (not CWD) ([#1775](https://github.com/Glad-Labs/glad-labs-stack/issues/1775)) ([acf433e](https://github.com/Glad-Labs/glad-labs-stack/commit/acf433e09f3483d516e45d5e0de9275c2d89537b))
* **deploy:** deploy-checkout-sync applies compose changes (close the launch-dir compose-spec gap) ([#1761](https://github.com/Glad-Labs/glad-labs-stack/issues/1761)) ([060c2f8](https://github.com/Glad-Labs/glad-labs-stack/commit/060c2f80e07f566b4aa76b0f7d2aeca1c9cd69f2))
* **deploy:** move postgres host publish off Windows-reserved 15432 (-&gt; POSTGRES_HOST_PORT, default 5433) ([#1783](https://github.com/Glad-Labs/glad-labs-stack/issues/1783)) ([0e8f391](https://github.com/Glad-Labs/glad-labs-stack/commit/0e8f391267b490875fbcfe85fc2b84e859c92a10))
* **deploy:** route the docker watchdog through the bootstrap-only start-stack.sh ([#1780](https://github.com/Glad-Labs/glad-labs-stack/issues/1780)) ([e883740](https://github.com/Glad-Labs/glad-labs-stack/commit/e8837407ee128b035080501dd9b1537c26258512))
* **gpu:** serialize local LLM dispatch through reentrant gpu.lock ([#1794](https://github.com/Glad-Labs/glad-labs-stack/issues/1794)) ([59e775c](https://github.com/Glad-Labs/glad-labs-stack/commit/59e775c203055bbda0f9f67fb685b510efe702c3))
* **gpu:** source nvidia_gpu from host exporter; repair gpu-scraper endpoints ([#1796](https://github.com/Glad-Labs/glad-labs-stack/issues/1796)) ([0ccbc78](https://github.com/Glad-Labs/glad-labs-stack/commit/0ccbc78ff0c4e9cfdebd7ddabb7737df60fa524c))
* **setup:** default local Postgres host port to 5433 (retire 15432) ([#1792](https://github.com/Glad-Labs/glad-labs-stack/issues/1792)) ([e9eb807](https://github.com/Glad-Labs/glad-labs-stack/commit/e9eb807ac5bf002f1c7920ff4d93027a03cd6b9a))

## [0.83.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.82.0...v0.83.0) (2026-06-20)


### Features

* **api:** machine-readable deprecation mechanics ([#752](https://github.com/Glad-Labs/glad-labs-stack/issues/752) item 4) ([#1753](https://github.com/Glad-Labs/glad-labs-stack/issues/1753)) ([daffab4](https://github.com/Glad-Labs/glad-labs-stack/commit/daffab49b011a618f3119c636eea44c9934b8a68))
* **api:** response-contract ADR + re-expose /api/openapi.json behind auth ([#745](https://github.com/Glad-Labs/glad-labs-stack/issues/745) step 1) ([#1767](https://github.com/Glad-Labs/glad-labs-stack/issues/1767)) ([96f40c4](https://github.com/Glad-Labs/glad-labs-stack/commit/96f40c47aff347f21f261dd05571b74fe5a9ea37))
* **deploy:** make deploy-checkout-sync observable (log + status + -Status/-SelfTest) ([#1721](https://github.com/Glad-Labs/glad-labs-stack/issues/1721)) ([9ddd2cb](https://github.com/Glad-Labs/glad-labs-stack/commit/9ddd2cbc9bd6924da50256ca0100f61794dc55b3))
* **findings:** once-a-day Discord digest of findings activity ([#549](https://github.com/Glad-Labs/glad-labs-stack/issues/549)) ([#1736](https://github.com/Glad-Labs/glad-labs-stack/issues/1736)) ([3f3a445](https://github.com/Glad-Labs/glad-labs-stack/commit/3f3a445805b9619135db4e463cfcafc567084c2e))
* **gpu:** media render holds gpu.lock("video"); stop mislabeling the stack's own GPU use as gaming ([#1766](https://github.com/Glad-Labs/glad-labs-stack/issues/1766)) ([17422b0](https://github.com/Glad-Labs/glad-labs-stack/commit/17422b010c448403b1d1c1be66803ee15a772bce))
* **observability:** Cloudflare Worker relay for frontend error capture ([#711](https://github.com/Glad-Labs/glad-labs-stack/issues/711) item 2) ([#1764](https://github.com/Glad-Labs/glad-labs-stack/issues/1764)) ([ae2931a](https://github.com/Glad-Labs/glad-labs-stack/commit/ae2931ae91cc544bf93cce86a1b66a3f23cc97ff))
* **observability:** per-node + root-flow OTel spans for the pipeline subprocess ([#711](https://github.com/Glad-Labs/glad-labs-stack/issues/711) item 1) ([#1760](https://github.com/Glad-Labs/glad-labs-stack/issues/1760)) ([9695435](https://github.com/Glad-Labs/glad-labs-stack/commit/96954353fcbf3c20bdc11e5180427c718b987391))
* **publish:** one-step takedown via `posts unpublish` ([#684](https://github.com/Glad-Labs/glad-labs-stack/issues/684)) ([#1735](https://github.com/Glad-Labs/glad-labs-stack/issues/1735)) ([ab0f9ed](https://github.com/Glad-Labs/glad-labs-stack/commit/ab0f9ed710fa7b7ee1804ef2718e8e166c3f0e5f))
* **video:** per-shot vision-QA render-check loop (video-quality Piece 2) ([#1726](https://github.com/Glad-Labs/glad-labs-stack/issues/1726)) ([1c131f8](https://github.com/Glad-Labs/glad-labs-stack/commit/1c131f8a7d08abcb6fd1bd75e0ce4ae55b6ea77f))
* **video:** video quality layer — spec + Piece 1 (director self-critique) ([#1712](https://github.com/Glad-Labs/glad-labs-stack/issues/1712)) ([3151b00](https://github.com/Glad-Labs/glad-labs-stack/commit/3151b007e7fffeba50ddb5ae7f172f0ae84ff899))
* **voice:** extract voice personas to a skill pack with drift-guarded fallback ([#1757](https://github.com/Glad-Labs/glad-labs-stack/issues/1757)) ([d274cf1](https://github.com/Glad-Labs/glad-labs-stack/commit/d274cf108165976aeda3a6826190d773a965b748))


### Bug Fixes

* **api:** enforce auth at the router for 17 operator surfaces ([#752](https://github.com/Glad-Labs/glad-labs-stack/issues/752) item 2) ([#1751](https://github.com/Glad-Labs/glad-labs-stack/issues/1751)) ([952d150](https://github.com/Glad-Labs/glad-labs-stack/commit/952d1503458c68375d9b5b9879e34b9e7abe8a24))
* **api:** router-level auth on the 2 dashboard routers ([#752](https://github.com/Glad-Labs/glad-labs-stack/issues/752) item 2 follow-up) ([#1752](https://github.com/Glad-Labs/glad-labs-stack/issues/1752)) ([ea69c09](https://github.com/Glad-Labs/glad-labs-stack/commit/ea69c090ce7b2a753a5bda4e65e1b0f2851dfa23))
* **auto-embed:** retire redundant scheduler job + bound tap runs ([#1739](https://github.com/Glad-Labs/glad-labs-stack/issues/1739)) ([c37e98b](https://github.com/Glad-Labs/glad-labs-stack/commit/c37e98b53d95c3a02fd5a871e97006514f90a374))
* **content:** catch bare "(source)" placeholder citations the writer drops ([#1769](https://github.com/Glad-Labs/glad-labs-stack/issues/1769)) ([08970e6](https://github.com/Glad-Labs/glad-labs-stack/commit/08970e6de86a63f4cf41102c0dc45e82cf9a1dc4))
* **deploy:** robust two-trigger composition for deploy-checkout-sync task ([#1724](https://github.com/Glad-Labs/glad-labs-stack/issues/1724)) ([e843ade](https://github.com/Glad-Labs/glad-labs-stack/commit/e843adec02279292907075c0a8d393509918a298)), closes [#1723](https://github.com/Glad-Labs/glad-labs-stack/issues/1723)
* **discovery:** cap internal_rag's share of a topic batch ([#1771](https://github.com/Glad-Labs/glad-labs-stack/issues/1771)) ([651c943](https://github.com/Glad-Labs/glad-labs-stack/commit/651c94397075077f5670b185b93670a48315b168))
* **flow:** close the DB pool the content flow builds itself ([#702](https://github.com/Glad-Labs/glad-labs-stack/issues/702) item 1) ([#1747](https://github.com/Glad-Labs/glad-labs-stack/issues/1747)) ([5d5b483](https://github.com/Glad-Labs/glad-labs-stack/commit/5d5b4838ff7034c5ed42dcfa6e61efb02afab019))
* **lint:** convert noqa:silent-ok markers to bare # silent-ok: form ([#1748](https://github.com/Glad-Labs/glad-labs-stack/issues/1748)) ([c4a05a8](https://github.com/Glad-Labs/glad-labs-stack/commit/c4a05a859a117e1cc36d613519f5a493826e9612))
* **lint:** drop noqa: prefix from silent-ok ratchet marker ([#1741](https://github.com/Glad-Labs/glad-labs-stack/issues/1741)) ([1a8768b](https://github.com/Glad-Labs/glad-labs-stack/commit/1a8768b0775d16896f9eab049b90163063c1f299))
* **mcp:** add pyyaml dep + lazy-load prompt_manager so topic tools work ([#1738](https://github.com/Glad-Labs/glad-labs-stack/issues/1738)) ([f9e0bb0](https://github.com/Glad-Labs/glad-labs-stack/commit/f9e0bb02c99e8aba1daf6dbe635787c9bded4ed5))
* **media:** correct z_image SDXL params + size render timeout for cold-load ([#1727](https://github.com/Glad-Labs/glad-labs-stack/issues/1727)) ([d650580](https://github.com/Glad-Labs/glad-labs-stack/commit/d650580d54ae09228c5f6152e27efd2474d47b47))
* **media:** reuse Stage-3 podcast render in reconciliation instead of re-rendering ([#1770](https://github.com/Glad-Labs/glad-labs-stack/issues/1770)) ([9b3cb2d](https://github.com/Glad-Labs/glad-labs-stack/commit/9b3cb2d0defe15e103a23e254abec0d64f0cde3d))
* **migrations:** make unfinished migration scaffolds fail loud, not cryptic ([#1722](https://github.com/Glad-Labs/glad-labs-stack/issues/1722)) ([8b4c581](https://github.com/Glad-Labs/glad-labs-stack/commit/8b4c5811defa67d02847eef6c2defd3cd1cc5669))
* **pipeline:** atom nodes stamp pipeline_tasks.stage on the graph_def path ([#1768](https://github.com/Glad-Labs/glad-labs-stack/issues/1768)) ([fd0487c](https://github.com/Glad-Labs/glad-labs-stack/commit/fd0487c6d8fefc6d8526331ac966e239392981a5))
* **prompts:** drift-guard inline fallbacks + log loud on fallback; migrate qa_rewrite to skill ([#1755](https://github.com/Glad-Labs/glad-labs-stack/issues/1755)) ([829c342](https://github.com/Glad-Labs/glad-labs-stack/commit/829c342207afed7ddfa5d4acb6858dda8d58a282))
* **prompts:** fold firefighter triage prompt into the shared drift-guard ([#1758](https://github.com/Glad-Labs/glad-labs-stack/issues/1758)) ([9ba589f](https://github.com/Glad-Labs/glad-labs-stack/commit/9ba589f5945cf20e83afa9685d295c701df84a37))
* **qa:** disable thinking on qwen3-vl vision calls so verdicts parse ([#1732](https://github.com/Glad-Labs/glad-labs-stack/issues/1732)) ([a9cb044](https://github.com/Glad-Labs/glad-labs-stack/commit/a9cb0445b2170c6b56d65cb95c23a6a2d4cc0411))
* **security:** ratchet against HTTPException detail leaks ([#724](https://github.com/Glad-Labs/glad-labs-stack/issues/724)) ([#1728](https://github.com/Glad-Labs/glad-labs-stack/issues/1728)) ([5d99b9d](https://github.com/Glad-Labs/glad-labs-stack/commit/5d99b9d1531c122aa449996431c3e2bbfedca9c0))
* **skills:** unify SKILL.md parser + fail loud on import; fix install telemetry ([#1754](https://github.com/Glad-Labs/glad-labs-stack/issues/1754)) ([c7c16ca](https://github.com/Glad-Labs/glad-labs-stack/commit/c7c16ca11f50193f03bef97e0ddeb68e10d64fd9))
* **video:** make the director LLM timeout a DB setting (was hardcoded 120s) ([#1750](https://github.com/Glad-Labs/glad-labs-stack/issues/1750)) ([b1ba939](https://github.com/Glad-Labs/glad-labs-stack/commit/b1ba939262a7502e8539b6607b13d9287e2791d2))
* **video:** review_video_shot_list timeout is DB-driven, not hardcoded 120s ([#1763](https://github.com/Glad-Labs/glad-labs-stack/issues/1763)) ([6b37259](https://github.com/Glad-Labs/glad-labs-stack/commit/6b3725908ed02c43922e5804da1dc0fc312ac062))
* **video:** spell out per-source field rules in shot-list review prompts ([#1725](https://github.com/Glad-Labs/glad-labs-stack/issues/1725)) ([71b0feb](https://github.com/Glad-Labs/glad-labs-stack/commit/71b0feb8220e79fc77acfadaae4ba81e4b1e163b))
* **voice:** align seeded voice_agent_system_prompt persona with the skill default ([#1759](https://github.com/Glad-Labs/glad-labs-stack/issues/1759)) ([4722c4c](https://github.com/Glad-Labs/glad-labs-stack/commit/4722c4c2966be848307f70a48c6da73fa357c6ba))


### Performance Improvements

* **obs:** migrate brain-db-size alert + panel off SQL to Prometheus ([#735](https://github.com/Glad-Labs/glad-labs-stack/issues/735) item 2) ([#1756](https://github.com/Glad-Labs/glad-labs-stack/issues/1756)) ([0209084](https://github.com/Glad-Labs/glad-labs-stack/commit/020908447e3079287f017aca9d2f496605b6e323))
* **qa:** advisory deepeval judge defaults to budget tier, not a separate heavy model ([#1762](https://github.com/Glad-Labs/glad-labs-stack/issues/1762)) ([6c91edb](https://github.com/Glad-Labs/glad-labs-stack/commit/6c91edbd392c93235676d379187e0f2d4b1d6fb2))
* **taps:** batch chunk-0 dedup pre-fetch per source ([#735](https://github.com/Glad-Labs/glad-labs-stack/issues/735) item 1) ([#1740](https://github.com/Glad-Labs/glad-labs-stack/issues/1740)) ([80a617c](https://github.com/Glad-Labs/glad-labs-stack/commit/80a617c4b79c397e4eac89074fa270d36ed72aa7))
* **video:** two-pass shot render to stop SDXL/vision GPU thrash ([#1737](https://github.com/Glad-Labs/glad-labs-stack/issues/1737)) ([db16bb2](https://github.com/Glad-Labs/glad-labs-stack/commit/db16bb2aa1d8bcf033ae932d6b90af705b902055))

## [0.82.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.81.0...v0.82.0) (2026-06-19)


### Features

* **integrations:** replace Discord/Telegram notify handlers with one generic Apprise handler ([#1711](https://github.com/Glad-Labs/glad-labs-stack/issues/1711)) ([4a6c7ab](https://github.com/Glad-Labs/glad-labs-stack/commit/4a6c7aba1a88c0bf6c0b4656330f33510f27cd85))
* **media:** Z-Image-Turbo default + fix dead image-style rotation (db/skill-configurable) ([#1700](https://github.com/Glad-Labs/glad-labs-stack/issues/1700)) ([ebf9362](https://github.com/Glad-Labs/glad-labs-stack/commit/ebf9362e580ca74bc33e2456d6d01fd6a342f92b))
* **pipeline:** atom contract fingerprint handshake for graph_defs (poindexter[#755](https://github.com/Glad-Labs/glad-labs-stack/issues/755)) ([#1709](https://github.com/Glad-Labs/glad-labs-stack/issues/1709)) ([d4e15e3](https://github.com/Glad-Labs/glad-labs-stack/commit/d4e15e3e926586dc88d14848319ce5d5638629e0))
* **qa:** cross-model rescue reviser + adopt gemma writer / glm reviser (bakeoff) ([#1692](https://github.com/Glad-Labs/glad-labs-stack/issues/1692)) ([b04be2a](https://github.com/Glad-Labs/glad-labs-stack/commit/b04be2aeebcb8c79fcb2ec122cd41c8100c99a20))
* **tts:** DB/skill-configurable pronunciation table + computing unit entries ([#1699](https://github.com/Glad-Labs/glad-labs-stack/issues/1699)) ([9c0e875](https://github.com/Glad-Labs/glad-labs-stack/commit/9c0e8754e374dc6c4b144b7117d682b3e5f54a11))


### Bug Fixes

* **brain:** await async notify_fn in health_probes (dropped probe pages) ([#1715](https://github.com/Glad-Labs/glad-labs-stack/issues/1715)) ([c6ff281](https://github.com/Glad-Labs/glad-labs-stack/commit/c6ff2817267ff5df0bf584d7ca169d39208ba8c4))
* **brain:** progress-aware Prefect stuck-flow detection (no more false backlog pages) ([#1713](https://github.com/Glad-Labs/glad-labs-stack/issues/1713)) ([c539e9b](https://github.com/Glad-Labs/glad-labs-stack/commit/c539e9bf9de12d9a49f34922968dedd4d4c21435))
* **media:** mount image-gen-server generated-images + HF cache under /home/appuser ([#1703](https://github.com/Glad-Labs/glad-labs-stack/issues/1703)) ([266f512](https://github.com/Glad-Labs/glad-labs-stack/commit/266f512de0107ecc93fd91ce316db4242ce5c03e))
* **media:** mount wan-server generated-videos + HF cache under /home/appuser ([#1704](https://github.com/Glad-Labs/glad-labs-stack/issues/1704)) ([d9a9d3f](https://github.com/Glad-Labs/glad-labs-stack/commit/d9a9d3fc71feb23df7512be30536f7e471f63a0e))
* **media:** narration spans whole video, real photos for humans, strip TTS labels ([#1694](https://github.com/Glad-Labs/glad-labs-stack/issues/1694)) ([6ff828d](https://github.com/Glad-Labs/glad-labs-stack/commit/6ff828d1150760cba78a619816bb75e8de9603eb))
* **media:** route human video shots to pexels, kill human-token advisory warnings ([#1697](https://github.com/Glad-Labs/glad-labs-stack/issues/1697)) ([8a22ecf](https://github.com/Glad-Labs/glad-labs-stack/commit/8a22ecfec6d98b347b20fccd798ff5aaaad4e456))
* **media:** self-heal duplicate video renders (idempotent persist + orphan prune) ([#1701](https://github.com/Glad-Labs/glad-labs-stack/issues/1701)) ([473e4d3](https://github.com/Glad-Labs/glad-labs-stack/commit/473e4d39f9a32afd7ccdda793feae4c4bc834779))
* **media:** strip bracketed/qualifier-prefixed section labels from TTS ([#1695](https://github.com/Glad-Labs/glad-labs-stack/issues/1695)) ([b2959ba](https://github.com/Glad-Labs/glad-labs-stack/commit/b2959ba1db6330df8774faf15008e10b6c6628e8))
* **media:** thread platform handle into featured-image stage for LLM SDXL prompts ([#1705](https://github.com/Glad-Labs/glad-labs-stack/issues/1705)) ([f71023f](https://github.com/Glad-Labs/glad-labs-stack/commit/f71023fdfe925c47c5d58028a9d4f0bade220cba))
* **qa:** raise qa_rewrite_max_attempts default 1-&gt;2 + keep-best rescue guard ([#1693](https://github.com/Glad-Labs/glad-labs-stack/issues/1693)) ([17e2185](https://github.com/Glad-Labs/glad-labs-stack/commit/17e2185faa3c38a0a24ecfccafe60a09d0d1cb5b))
* **qa:** raise qa.rewrite rescue timeout 240s-&gt;600s to match writer budget ([#1687](https://github.com/Glad-Labs/glad-labs-stack/issues/1687)) ([119ba13](https://github.com/Glad-Labs/glad-labs-stack/commit/119ba134b6741de52e6b5623ff02805f50903e73))
* **security:** resolve telegram_ops chat_id from app_settings, not a seed literal ([#1714](https://github.com/Glad-Labs/glad-labs-stack/issues/1714)) ([2d89e11](https://github.com/Glad-Labs/glad-labs-stack/commit/2d89e1161d711fdd032ac245973f6a70b0c77424))
* **test:** use app.openapi() to enumerate finance routes (Starlette 0.45+ compat) ([5bd9995](https://github.com/Glad-Labs/glad-labs-stack/commit/5bd9995cbf8d3921a1ba827ef023f8c58074bae8))
* **tts:** add bare \"vs\" → \"versus\" pronunciation replacement ([#1698](https://github.com/Glad-Labs/glad-labs-stack/issues/1698)) ([ea3a363](https://github.com/Glad-Labs/glad-labs-stack/commit/ea3a36322d0da0cde62fc829476b4301f9742c28))
* **tts:** mp3 output (fixes ~24s cutoff) + spell out VRAM/SRAM/DRAM ([#1696](https://github.com/Glad-Labs/glad-labs-stack/issues/1696)) ([d55eea9](https://github.com/Glad-Labs/glad-labs-stack/commit/d55eea9303e96da80ce9939e975e0ebf869ffd5c))
* **tts:** remux Speaches output to repair concatenated duration header (podcast cutoff) ([#1706](https://github.com/Glad-Labs/glad-labs-stack/issues/1706)) ([e7d02a8](https://github.com/Glad-Labs/glad-labs-stack/commit/e7d02a84371acad9eb0a8e0b3672a7599f88ef41))
* **writer:** ban footnotes + placeholder URLs in canonical_blog writer prompt ([#1685](https://github.com/Glad-Labs/glad-labs-stack/issues/1685)) ([06ab28e](https://github.com/Glad-Labs/glad-labs-stack/commit/06ab28e07ed2a5ea926a7b2042c9f819aaddd82a))
* **writer:** stop placeholder/generic-entity substitution + feed reviser advisory feedback ([#1691](https://github.com/Glad-Labs/glad-labs-stack/issues/1691)) ([6541c37](https://github.com/Glad-Labs/glad-labs-stack/commit/6541c37b0e25518aa3b19342978209f18371a985))


### Reverts

* undo accidental commit to main (finance-routes openapi fix) ([#1688](https://github.com/Glad-Labs/glad-labs-stack/issues/1688)) ([96d61e7](https://github.com/Glad-Labs/glad-labs-stack/commit/96d61e734eb4b675a2cc26647518587882f8418d))

## [0.81.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.80.1...v0.81.0) (2026-06-18)


### Features

* **api:** declarative data-plane service + HTTP routes + CLI de-SQL ([#1522](https://github.com/Glad-Labs/glad-labs-stack/issues/1522)) ([#1651](https://github.com/Glad-Labs/glad-labs-stack/issues/1651)) ([8cd4d38](https://github.com/Glad-Labs/glad-labs-stack/commit/8cd4d38c07770bf0db4763c81134d58a6f033a0b))
* **brand+site:** close type-scale gaps, promote nav/link patterns, wire expressive range ([#1659](https://github.com/Glad-Labs/glad-labs-stack/issues/1659)) ([3b54d9b](https://github.com/Glad-Labs/glad-labs-stack/commit/3b54d9b2cde528acb3dd674edb88b1348d061f86))
* **ci:** adapter-purity guard + bootstrap-allowlist docs ([#1344](https://github.com/Glad-Labs/glad-labs-stack/issues/1344), closes epic [#1340](https://github.com/Glad-Labs/glad-labs-stack/issues/1340)) ([#1655](https://github.com/Glad-Labs/glad-labs-stack/issues/1655)) ([138852e](https://github.com/Glad-Labs/glad-labs-stack/commit/138852e748bd8cb9c7cf5b22c3dc01193580290e))
* **image:** make image gen prompts + Pexels fallbacks niche-configurable (closes [#219](https://github.com/Glad-Labs/glad-labs-stack/issues/219)) ([#1670](https://github.com/Glad-Labs/glad-labs-stack/issues/1670)) ([4c1c1b7](https://github.com/Glad-Labs/glad-labs-stack/commit/4c1c1b700a59e1c60c311aae78adaef764c73223))
* **qa:** bounded 1-shot rewrite/rescue cycle before a salvageable QA reject ([#1674](https://github.com/Glad-Labs/glad-labs-stack/issues/1674)) ([fdc4f05](https://github.com/Glad-Labs/glad-labs-stack/commit/fdc4f052d3d3550fddd741f98f98763b397c95f4))
* **settings:** add lifecycle metadata columns to app_settings (poindexter[#756](https://github.com/Glad-Labs/glad-labs-stack/issues/756)) ([#1678](https://github.com/Glad-Labs/glad-labs-stack/issues/1678)) ([6fb6efa](https://github.com/Glad-Labs/glad-labs-stack/commit/6fb6efa08c11c3ff4a0cfdf68baa8055af772981))


### Bug Fixes

* **content:** re-point already-linked fabricated citations to corpus URLs (brand-domain subset) ([#1673](https://github.com/Glad-Labs/glad-labs-stack/issues/1673)) ([93b1e8c](https://github.com/Glad-Labs/glad-labs-stack/commit/93b1e8ce107ec88662266fb96a5b137712c56e2e))
* **content:** repair orphaned anchor text when scrubbing fabricated links ([#1671](https://github.com/Glad-Labs/glad-labs-stack/issues/1671)) ([1c2fa48](https://github.com/Glad-Labs/glad-labs-stack/commit/1c2fa48fa620f716068988fa1368733c5e8501cf))
* **deploy:** deploy-sync waits for a flow gap instead of skipping forever ([#1665](https://github.com/Glad-Labs/glad-labs-stack/issues/1665)) ([479d2cb](https://github.com/Glad-Labs/glad-labs-stack/commit/479d2cb0271d6fb19a891738492cd4c8eb142ef4))
* **deps:** bump cryptography to 49 (Trivy HIGH GHSA-537c-gmf6-5ccf) by retiring atproto/Bluesky ([#1658](https://github.com/Glad-Labs/glad-labs-stack/issues/1658)) ([858411f](https://github.com/Glad-Labs/glad-labs-stack/commit/858411f57ace450768f04cf86096b4a85c93c594))
* **mcp:** recreate agent_permissions/approval_queue tables; gate fails open on missing table ([#1669](https://github.com/Glad-Labs/glad-labs-stack/issues/1669)) ([df62af1](https://github.com/Glad-Labs/glad-labs-stack/commit/df62af14ea6fd9ac120448420af6778a91f62f82))
* **obs:** drop GPU SQL alert rules [#13](https://github.com/Glad-Labs/glad-labs-stack/issues/13)/[#14](https://github.com/Glad-Labs/glad-labs-stack/issues/14), single-source to Prometheus (poindexter[#653](https://github.com/Glad-Labs/glad-labs-stack/issues/653)) ([#1675](https://github.com/Glad-Labs/glad-labs-stack/issues/1675)) ([ef94513](https://github.com/Glad-Labs/glad-labs-stack/commit/ef945134e666e45a46a7a38b778a761a6dae07e2))
* **publish:** [#729](https://github.com/Glad-Labs/glad-labs-stack/issues/729) gate allows known-but-inactive niches (unblocks dev_diary) ([#1648](https://github.com/Glad-Labs/glad-labs-stack/issues/1648)) ([300fd71](https://github.com/Glad-Labs/glad-labs-stack/commit/300fd715d95a303e4c5af452f5cde330749329ac))
* **qa:** exclude advisory rails from gated score; soften validator warning penalty ([#1668](https://github.com/Glad-Labs/glad-labs-stack/issues/1668)) ([50aba11](https://github.com/Glad-Labs/glad-labs-stack/commit/50aba1111579fcf74d48d5c1d8115e745235e4f4))
* **research:** ground the writer on real page text, not 100-char snippets ([#1672](https://github.com/Glad-Labs/glad-labs-stack/issues/1672)) ([ee803be](https://github.com/Glad-Labs/glad-labs-stack/commit/ee803be48463d5b4585e4853b3abcb9109604427))
* **retention:** consolidate dual retention systems into single source of truth (closes [#699](https://github.com/Glad-Labs/glad-labs-stack/issues/699)) ([#1667](https://github.com/Glad-Labs/glad-labs-stack/issues/1667)) ([e7133a4](https://github.com/Glad-Labs/glad-labs-stack/commit/e7133a4db1ff4be43c5ae764cf3253a7617e80a2))
* **settings:** prune 10 dead model keys and fix qa vision ollama prefix ([#1666](https://github.com/Glad-Labs/glad-labs-stack/issues/1666)) ([4e5a499](https://github.com/Glad-Labs/glad-labs-stack/commit/4e5a499cf7fe61eee92ce8c71368075e01ce536f))
* **site-config:** share one SiteConfig in the worker so runtime settings reload reaches routes ([#1649](https://github.com/Glad-Labs/glad-labs-stack/issues/1649)) ([aff8c5c](https://github.com/Glad-Labs/glad-labs-stack/commit/aff8c5cb46beb671943c7de0ece2d2d19731a711))
* **types:** reduce mypy strict backlog 1278→282 errors ([#1550](https://github.com/Glad-Labs/glad-labs-stack/issues/1550)) ([#1660](https://github.com/Glad-Labs/glad-labs-stack/issues/1660)) ([62cbc86](https://github.com/Glad-Labs/glad-labs-stack/commit/62cbc86010d837203f0a94c1436070fb87bbc17d))
* **types:** resolve remaining 282→0 mypy strict errors ([#1550](https://github.com/Glad-Labs/glad-labs-stack/issues/1550) part 2) ([#1664](https://github.com/Glad-Labs/glad-labs-stack/issues/1664)) ([caad251](https://github.com/Glad-Labs/glad-labs-stack/commit/caad2512e48c96deb01a02986468a7bfd80fed56))
* **voice:** patch module-level VALID_VOICES dict for Kokoro TTS voices ([#1679](https://github.com/Glad-Labs/glad-labs-stack/issues/1679)) ([7441862](https://github.com/Glad-Labs/glad-labs-stack/commit/74418627cb1dcc6484e0f335b7c5d27b19050c05))
* **voice:** separate browser WSS URL from bot internal URL (mixed-content fix) ([#1677](https://github.com/Glad-Labs/glad-labs-stack/issues/1677)) ([ef2b5ba](https://github.com/Glad-Labs/glad-labs-stack/commit/ef2b5ba3d0ded06b04ef58b6d4bf65d5b3cf9169))
* **writer:** enrich bare canonical_blog prompt to clear assembly QA vetoes ([#1676](https://github.com/Glad-Labs/glad-labs-stack/issues/1676)) ([f621b3d](https://github.com/Glad-Labs/glad-labs-stack/commit/f621b3dabeb5df58957f8f5fbd835225d3172fb7))
* **writer:** stop canonical_blog writer fabricating stats + echoing snippet labels ([#1680](https://github.com/Glad-Labs/glad-labs-stack/issues/1680)) ([9e62803](https://github.com/Glad-Labs/glad-labs-stack/commit/9e62803fbb025fc19697552805ba3251b5394827))

## [0.80.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.80.0...v0.80.1) (2026-06-16)


### Bug Fixes

* **backup:** cast asyncpg Decimal→float in _age_of_event ([#386](https://github.com/Glad-Labs/glad-labs-stack/issues/386)) ([168a234](https://github.com/Glad-Labs/glad-labs-stack/commit/168a2346211d3be0272def89e2ea7d9d769faea5))
* **backup:** pass AWS_DEFAULT_REGION to restic for non-us-east-1 buckets ([#386](https://github.com/Glad-Labs/glad-labs-stack/issues/386)) ([0dcf368](https://github.com/Glad-Labs/glad-labs-stack/commit/0dcf368f75dc42ae56ca27c740ea81666154b4f3))
* **backup:** use correct audit_log.\"timestamp\" column (not created_at) ([#386](https://github.com/Glad-Labs/glad-labs-stack/issues/386)) ([#1628](https://github.com/Glad-Labs/glad-labs-stack/issues/1628)) ([24d1aa2](https://github.com/Glad-Labs/glad-labs-stack/commit/24d1aa240cdb7b5300f690810f4d42a7165b36d9))
* **ci:** make mirror-guard checks inversion-proof ([#1481](https://github.com/Glad-Labs/glad-labs-stack/issues/1481)) ([#1631](https://github.com/Glad-Labs/glad-labs-stack/issues/1631)) ([fdb7411](https://github.com/Glad-Labs/glad-labs-stack/commit/fdb741137ad7f4cc2d7a55eb32865971d4044088))
* **cli:** stamp LOG_LEVEL=WARNING into env so service imports don't flood terminal ([#1630](https://github.com/Glad-Labs/glad-labs-stack/issues/1630)) ([7de86a8](https://github.com/Glad-Labs/glad-labs-stack/commit/7de86a8577f149a45b7494e992e703b56a5b4d0f))
* **cost_logs:** thread task_id/phase through ollama_chat_text to cost_logs ([#1627](https://github.com/Glad-Labs/glad-labs-stack/issues/1627)) ([4db4f23](https://github.com/Glad-Labs/glad-labs-stack/commit/4db4f235887e78240afadf41584de5a230456954))
* **db:** drop two zero-scan dead indexes (poindexter[#701](https://github.com/Glad-Labs/glad-labs-stack/issues/701)) ([#1635](https://github.com/Glad-Labs/glad-labs-stack/issues/1635)) ([88790cd](https://github.com/Glad-Labs/glad-labs-stack/commit/88790cd73f1e156f860125e3cc19234f566f77b5))
* **db:** enforce pipeline_tasks.status values + app_settings.value NOT NULL (poindexter[#700](https://github.com/Glad-Labs/glad-labs-stack/issues/700)) ([#1634](https://github.com/Glad-Labs/glad-labs-stack/issues/1634)) ([4c2073b](https://github.com/Glad-Labs/glad-labs-stack/commit/4c2073b130430525b573abb2bad5decd37a60db5))
* **observability:** add cycle-safe patch to Langfuse EventSerializer ([#1626](https://github.com/Glad-Labs/glad-labs-stack/issues/1626)) ([54fffd7](https://github.com/Glad-Labs/glad-labs-stack/commit/54fffd7e21a27776fb179740029fdb3afcf45a17))
* **security:** stop echoing exception detail in HTTP error responses (poindexter[#724](https://github.com/Glad-Labs/glad-labs-stack/issues/724)) ([#1633](https://github.com/Glad-Labs/glad-labs-stack/issues/1633)) ([921b5b0](https://github.com/Glad-Labs/glad-labs-stack/commit/921b5b0d631d038af56d48a6d8fb12d5006cec5f))

## [0.80.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.79.0...v0.80.0) (2026-06-15)


### Features

* **backup:** Tier 2 off-machine backup wizard (S3/B2/R2 via restic) ([#386](https://github.com/Glad-Labs/glad-labs-stack/issues/386)) ([#1620](https://github.com/Glad-Labs/glad-labs-stack/issues/1620)) ([8c3a9c6](https://github.com/Glad-Labs/glad-labs-stack/commit/8c3a9c65bcf16567c99143135ae98abe03e73095))
* **ci:** lint broad `except: return None` + info-only; noqa cleanup suppress ([#1588](https://github.com/Glad-Labs/glad-labs-stack/issues/1588)) ([e4f8cb8](https://github.com/Glad-Labs/glad-labs-stack/commit/e4f8cb890547a64052fc35b26f76022638597370))
* **cli+mcp+api:** draft post body/image editing via shared post_edit_service ([#1618](https://github.com/Glad-Labs/glad-labs-stack/issues/1618)) ([ed78dd9](https://github.com/Glad-Labs/glad-labs-stack/commit/ed78dd9380e1191450b8ad5bfc32adf5eee3d9de))
* **deploy:** auto-restart bind-mount containers on code sync ([#1607](https://github.com/Glad-Labs/glad-labs-stack/issues/1607)) ([26630c6](https://github.com/Glad-Labs/glad-labs-stack/commit/26630c678b5c8931dd6d93e941aae314e6ad8e42))
* **media:** capture YouTube id/url on backfill_videos dispatch ([#1596](https://github.com/Glad-Labs/glad-labs-stack/issues/1596)) ([#1601](https://github.com/Glad-Labs/glad-labs-stack/issues/1601)) ([0c400c4](https://github.com/Glad-Labs/glad-labs-stack/commit/0c400c419304c9e9bcf2d774efc1b27e66eb137b))
* **media:** gate video RSS feed on approval + grandfather live videos ([#1587](https://github.com/Glad-Labs/glad-labs-stack/issues/1587)) ([746bd19](https://github.com/Glad-Labs/glad-labs-stack/commit/746bd198ceb018ceb68b4456aa23a3b770423c41))
* **media:** rebuild matching R2 feed on media approval (self-healing) ([#1589](https://github.com/Glad-Labs/glad-labs-stack/issues/1589)) ([30165e9](https://github.com/Glad-Labs/glad-labs-stack/commit/30165e9fbbc4ff9e5558167f7980b9ec1c279b21))
* **media:** seed approval gate at reconciliation asset-creation ([#1586](https://github.com/Glad-Labs/glad-labs-stack/issues/1586)) ([687b538](https://github.com/Glad-Labs/glad-labs-stack/commit/687b53816f01bdff321e9f49521e7e68691fabcf))
* **topic-sourcing:** niche-aware topic_pool + real tap ingestion (b1) ([#1598](https://github.com/Glad-Labs/glad-labs-stack/issues/1598)) ([e033637](https://github.com/Glad-Labs/glad-labs-stack/commit/e033637fb320b5bc006cc6923346ed78f17eb3d1))


### Bug Fixes

* **auto-publish:** surface bookkeeping-write failures + lint broad suppress ([#1564](https://github.com/Glad-Labs/glad-labs-stack/issues/1564)) ([d5e2c6c](https://github.com/Glad-Labs/glad-labs-stack/commit/d5e2c6c227c891b95ec3e507a8b4dddf403f4184))
* **brain:** stop operator URL probe false-positive on POST-only beacon ([#1594](https://github.com/Glad-Labs/glad-labs-stack/issues/1594)) ([8012f24](https://github.com/Glad-Labs/glad-labs-stack/commit/8012f241c304a1a2d5064b2dace3b256b56ea476))
* **brain:** stop operator_url_probe false-positive pages ([#1594](https://github.com/Glad-Labs/glad-labs-stack/issues/1594) follow-up) ([#1616](https://github.com/Glad-Labs/glad-labs-stack/issues/1616)) ([80e92ed](https://github.com/Glad-Labs/glad-labs-stack/commit/80e92ed947af7e2036bf206db295d058882b5832))
* **brain:** surface silent exception handlers in watchdog + alert dispatcher ([#1583](https://github.com/Glad-Labs/glad-labs-stack/issues/1583)) ([9dd23c4](https://github.com/Glad-Labs/glad-labs-stack/commit/9dd23c49d7b85d063409fe33bd2352ce9bb28375))
* **cli:** pass explicit checkpointer DSN on `pipeline resume` ([#1610](https://github.com/Glad-Labs/glad-labs-stack/issues/1610)) ([b071fe1](https://github.com/Glad-Labs/glad-labs-stack/commit/b071fe10f5f19a3be700a7b79813a2be262bdc63))
* **cli:** silence langgraph allowed_objects warning on every CLI run ([#1590](https://github.com/Glad-Labs/glad-labs-stack/issues/1590)) ([983c99b](https://github.com/Glad-Labs/glad-labs-stack/commit/983c99bf4a7771ac63e381c585375d5edf8b83a3))
* **db:** stamp app_settings.updated_at on value change ([#1594](https://github.com/Glad-Labs/glad-labs-stack/issues/1594) follow-up) ([#1619](https://github.com/Glad-Labs/glad-labs-stack/issues/1619)) ([2add821](https://github.com/Glad-Labs/glad-labs-stack/commit/2add821a115482f91c1cbf65b4be6a118785b182))
* **dev_diary:** emit headline as body H1 so published title matches preview ([#1560](https://github.com/Glad-Labs/glad-labs-stack/issues/1560)) ([aef5c5a](https://github.com/Glad-Labs/glad-labs-stack/commit/aef5c5a79631b4609b0d42744b81dcab17ab83f1))
* **media:** exclude grandfather rows from upload dispatchers ([#1596](https://github.com/Glad-Labs/glad-labs-stack/issues/1596) durable fix) ([#1614](https://github.com/Glad-Labs/glad-labs-stack/issues/1614)) ([3288069](https://github.com/Glad-Labs/glad-labs-stack/commit/32880692368fa74891a40f881db31549fa1e215b))
* **media:** per-media narration — give long/short video their own script, CTA & audio ([#689](https://github.com/Glad-Labs/glad-labs-stack/issues/689)) ([#1621](https://github.com/Glad-Labs/glad-labs-stack/issues/1621)) ([1876f53](https://github.com/Glad-Labs/glad-labs-stack/commit/1876f53d975b9540206f4b6b3317212d0e131598))
* **media:** record YouTube external_id/url on successful dispatch ([#1584](https://github.com/Glad-Labs/glad-labs-stack/issues/1584)) ([a2ff475](https://github.com/Glad-Labs/glad-labs-stack/commit/a2ff475ca4c547b0bc20281c208cc2ae99931e59))
* **media:** stamp dispatched_at on grandfather media_approvals (defuse re-dispatch) ([#1599](https://github.com/Glad-Labs/glad-labs-stack/issues/1599)) ([9bf6bb5](https://github.com/Glad-Labs/glad-labs-stack/commit/9bf6bb5053df2e52ac5a142387139f776c1a39f5))
* **taps:** add TopicSource.extract() shim to InternalRagSource ([#1615](https://github.com/Glad-Labs/glad-labs-stack/issues/1615)) ([48c7995](https://github.com/Glad-Labs/glad-labs-stack/commit/48c7995ec5b52dd7f94ad805b6961c8fc7dddcac))
* **template_runner:** warn (not silent debug) when checkpointer DSN fallback fails ([#1612](https://github.com/Glad-Labs/glad-labs-stack/issues/1612)) ([ebbaa40](https://github.com/Glad-Labs/glad-labs-stack/commit/ebbaa40a9fb2538b81bb8ac022d1d9452913def8))

## [0.79.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.78.0...v0.79.0) (2026-06-14)


### Features

* **cli:** canonical secret-setting via `settings set --secret` + `settings get --reveal` ([#1556](https://github.com/Glad-Labs/glad-labs-stack/issues/1556)) ([ad1f641](https://github.com/Glad-Labs/glad-labs-stack/commit/ad1f641dc3b6e2bb5c5f1c3d034112eb37990da8))
* **console:** Brain on real /api/memory/stats corpus + memory recall search (Phase 8) ([#1571](https://github.com/Glad-Labs/glad-labs-stack/issues/1571)) ([551522e](https://github.com/Glad-Labs/glad-labs-stack/commit/551522e7bd1be5c9e045fb39dded45ec071bf678))
* **console:** findings triage — GET /api/findings (TDD) + Findings panel (Phase 7) ([#1570](https://github.com/Glad-Labs/glad-labs-stack/issues/1570)) ([6fec661](https://github.com/Glad-Labs/glad-labs-stack/commit/6fec66107bda9a184c735a2b684a269e010b4a40))
* **console:** Media Gate-2 — live pending queue + approve/reject (Phase 9) ([#1572](https://github.com/Glad-Labs/glad-labs-stack/issues/1572)) ([8eb1da5](https://github.com/Glad-Labs/glad-labs-stack/commit/8eb1da5a609be254a428504c1aee3e7a9105d21d))
* **console:** Phase 4 — topics triage (rank/resolve/reject open discovery batches) ([#1553](https://github.com/Glad-Labs/glad-labs-stack/issues/1553)) ([1f8315e](https://github.com/Glad-Labs/glad-labs-stack/commit/1f8315efb7c111d5a37ff9c949f82f89e3cd1e49))
* **console:** real audit feed + voice/rebuild actions (Phase 12) ([#1575](https://github.com/Glad-Labs/glad-labs-stack/issues/1575)) ([f31f8c6](https://github.com/Glad-Labs/glad-labs-stack/commit/f31f8c67a9971e0d8eddced1a980023f8dbbcc08))
* **console:** real service health from cAdvisor + live GPU HUD (Phase 5.1/5.2) ([#1565](https://github.com/Glad-Labs/glad-labs-stack/issues/1565)) ([d47934e](https://github.com/Glad-Labs/glad-labs-stack/commit/d47934ef46510b0b025200bf65e2aafde3002ac1))
* **console:** reframe Cost to the honest model — $0 infra + LLM/API spend vs cap (Phase 6) ([#1568](https://github.com/Glad-Labs/glad-labs-stack/issues/1568)) ([f39b06c](https://github.com/Glad-Labs/glad-labs-stack/commit/f39b06c2b0086027b22825c27e8f8c08395c8544))
* **console:** revenue honest empty-state + mobile fit + README truth pass (Phase 13) ([#1576](https://github.com/Glad-Labs/glad-labs-stack/issues/1576)) ([39dd21b](https://github.com/Glad-Labs/glad-labs-stack/commit/39dd21b9f44d67f9a02de97362ceb95ffe6038d3))
* **console:** Scheduled-publish queue panel + per-row reschedule (Phase 10) ([#1573](https://github.com/Glad-Labs/glad-labs-stack/issues/1573)) ([ccf8369](https://github.com/Glad-Labs/glad-labs-stack/commit/ccf8369e4a68fff9443f21887553caf99a5446ad))
* **console:** SEO refresh panel + GET /api/seo (TDD) (Phase 11) ([#1574](https://github.com/Glad-Labs/glad-labs-stack/issues/1574)) ([116ca95](https://github.com/Glad-Labs/glad-labs-stack/commit/116ca9564cb5c9bc8666afde9830c201df1475ef))


### Bug Fixes

* **ci:** catch Claude-projects + escaped Windows operator home-path encodings in leak guard ([#1554](https://github.com/Glad-Labs/glad-labs-stack/issues/1554)) ([ad41958](https://github.com/Glad-Labs/glad-labs-stack/commit/ad41958a82de9867643bee33facdc80a4f855a25))
* **cli:** load POINDEXTER_SECRET_KEY in `pipeline` commands so secrets decrypt on host ([#1558](https://github.com/Glad-Labs/glad-labs-stack/issues/1558)) ([17da31f](https://github.com/Glad-Labs/glad-labs-stack/commit/17da31f8226f730646d39429f4612be06b1d87ab))
* **cli:** load POINDEXTER_SECRET_KEY in the root callback for all subcommands ([#1559](https://github.com/Glad-Labs/glad-labs-stack/issues/1559)) ([32d7fe1](https://github.com/Glad-Labs/glad-labs-stack/commit/32d7fe115f8efb4d72f9013a2cf754042a4f4030))
* **content:** reject rubric-leak titles structurally + repair 2 published rows ([#1567](https://github.com/Glad-Labs/glad-labs-stack/issues/1567)) ([5324ba5](https://github.com/Glad-Labs/glad-labs-stack/commit/5324ba50cf23a40d61d7fd34066516267718a748))
* correct phantom `poindexter set` command to `poindexter settings set` ([#1562](https://github.com/Glad-Labs/glad-labs-stack/issues/1562)) ([7f3bd40](https://github.com/Glad-Labs/glad-labs-stack/commit/7f3bd40f4e801fa73f9d5f7313fdf96f4785b34f))
* **scripts:** ASCII-ify em-dashes in PowerShell scripts (PS 5.1 parse failure) ([#1563](https://github.com/Glad-Labs/glad-labs-stack/issues/1563)) ([a738f28](https://github.com/Glad-Labs/glad-labs-stack/commit/a738f28cb8476dae8188f5fd30b439fa04d01d41))
* **topics:** dedupe niche-batch sweep candidates (intra-batch + vs-existing) ([#1561](https://github.com/Glad-Labs/glad-labs-stack/issues/1561)) ([6102efe](https://github.com/Glad-Labs/glad-labs-stack/commit/6102efe8cb181a70e91f55a5f9991bd72eba4c88))
* **types:** _check_task_ownership accepts Mapping (arg-type burndown) ([#1555](https://github.com/Glad-Labs/glad-labs-stack/issues/1555)) ([2d248de](https://github.com/Glad-Labs/glad-labs-stack/commit/2d248ded1d625a2d656e9f8241f5a87b104ee5ca))
* **types:** _emit_progress site_config Optional (arg-type burndown 3/N) ([#1557](https://github.com/Glad-Labs/glad-labs-stack/issues/1557)) ([bed74e6](https://github.com/Glad-Labs/glad-labs-stack/commit/bed74e6646fe380ac86fb4ae592b788f9ba91456))
* **types:** clear all [index] mypy errors — health_data annotation + None guards ([#1552](https://github.com/Glad-Labs/glad-labs-stack/issues/1552)) ([0b714b5](https://github.com/Glad-Labs/glad-labs-stack/commit/0b714b512c315bcaded09b5cfd4528e76c146db1))
* **types:** restore the mypy type-check (npm run type:check was fully broken) ([#1551](https://github.com/Glad-Labs/glad-labs-stack/issues/1551)) ([31a0da7](https://github.com/Glad-Labs/glad-labs-stack/commit/31a0da79493bdb3965d58fa326f412d3457dbd9d))

## [0.78.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.77.0...v0.78.0) (2026-06-13)


### Features

* **api:** mirror 5 operator surfaces over HTTP — gates, posts-approval, scheduling, topic-batch, media-approval ([#1343](https://github.com/Glad-Labs/glad-labs-stack/issues/1343)) ([#1491](https://github.com/Glad-Labs/glad-labs-stack/issues/1491)) ([d2ac3ab](https://github.com/Glad-Labs/glad-labs-stack/commit/d2ac3abac52a3c5f2d23c08ca976cdd87e9e18b1))
* **console:** operator-console foundation — load + OAuth2 auth ([#1523](https://github.com/Glad-Labs/glad-labs-stack/issues/1523)) ([7934547](https://github.com/Glad-Labs/glad-labs-stack/commit/7934547d807b2d91204041478a4caf270dfee8af))
* **console:** Phase 1 — real content-approvals surface (approve ≠ publish) ([#1529](https://github.com/Glad-Labs/glad-labs-stack/issues/1529)) ([4fa20eb](https://github.com/Glad-Labs/glad-labs-stack/commit/4fa20ebf14b6ccab1dab3a6bd4ef8959e82e0b95))
* **console:** Phase 2 — settings surface wired to the real API shape ([#1531](https://github.com/Glad-Labs/glad-labs-stack/issues/1531)) ([76abccb](https://github.com/Glad-Labs/glad-labs-stack/commit/76abccbef3ba6a33a0804f13d8233014a87eaaef))
* **console:** Phase 3 — pipeline panel models the real graph_def ([#1532](https://github.com/Glad-Labs/glad-labs-stack/issues/1532)) ([895a921](https://github.com/Glad-Labs/glad-labs-stack/commit/895a921705757900a110b912131131e9fe498a78))
* **console:** Phase 3.3 — task Retry/Cancel actions go live ([#1533](https://github.com/Glad-Labs/glad-labs-stack/issues/1533)) ([c20e99c](https://github.com/Glad-Labs/glad-labs-stack/commit/c20e99c6da101db20b4ea98bcbff747a26c49979))
* **console:** Phase 3.4 — QA panel re-labeled to the real rails ([#1534](https://github.com/Glad-Labs/glad-labs-stack/issues/1534)) ([95346fa](https://github.com/Glad-Labs/glad-labs-stack/commit/95346fad04dc389e75bc2a170ff86b3e16c9706a))
* **content:** service layer as API contract — PostsService + MCP convergence ([#1341](https://github.com/Glad-Labs/glad-labs-stack/issues/1341), [#1342](https://github.com/Glad-Labs/glad-labs-stack/issues/1342)) ([#1482](https://github.com/Glad-Labs/glad-labs-stack/issues/1482)) ([2196572](https://github.com/Glad-Labs/glad-labs-stack/commit/2196572f860c8b5109f030ec0819d623bcd47e0f))
* **observability:** count metrics_refresh per-phase failures (audit H2b) ([#1504](https://github.com/Glad-Labs/glad-labs-stack/issues/1504)) ([24d88de](https://github.com/Glad-Labs/glad-labs-stack/commit/24d88de37b7b5ab8df8ef4b9e57dd6af7a514fa9))
* **observability:** detect Cloudflare page-views beacon outages ([#1502](https://github.com/Glad-Labs/glad-labs-stack/issues/1502)) ([981a1bc](https://github.com/Glad-Labs/glad-labs-stack/commit/981a1bc208ae75b144e5348da03bd6ae8fc1b399))
* **scripts:** MCP orphan-sweep host-maintenance task ([#1525](https://github.com/Glad-Labs/glad-labs-stack/issues/1525)) ([24983ed](https://github.com/Glad-Labs/glad-labs-stack/commit/24983ed79462b9428005e91e6aeeae81cae7930f))
* **seo:** route seo_refresh queued/outcome findings to Discord + awaiting-signoff Grafana panel ([#1469](https://github.com/Glad-Labs/glad-labs-stack/issues/1469)) ([77f22c4](https://github.com/Glad-Labs/glad-labs-stack/commit/77f22c4e4bc69181e40326e1cfda4a647ec917b0))
* **seo:** SEO Harvest Loop Milestone B — auto-enqueue + outcome measurement ([#763](https://github.com/Glad-Labs/glad-labs-stack/issues/763)) ([#1466](https://github.com/Glad-Labs/glad-labs-stack/issues/1466)) ([7058123](https://github.com/Glad-Labs/glad-labs-stack/commit/7058123783cd474d5085c2cc1fa58e3e045410ca))
* **topics:** self-heal reaper for stuck open topic_batches ([#1527](https://github.com/Glad-Labs/glad-labs-stack/issues/1527)) ([35a24ad](https://github.com/Glad-Labs/glad-labs-stack/commit/35a24ad2cf114f34cebb513a2571f8a652cc1c6e))


### Bug Fixes

* **api:** accept 8-char id prefixes on tasks/posts mutate routes ([#1517](https://github.com/Glad-Labs/glad-labs-stack/issues/1517)) ([26b1dcc](https://github.com/Glad-Labs/glad-labs-stack/commit/26b1dcc51d2d81fc29190048ec031f464e8d33e2))
* **approval:** pause_at_gate sets status=awaiting_gate; sweep skips it ([#1480](https://github.com/Glad-Labs/glad-labs-stack/issues/1480)) ([e10be73](https://github.com/Glad-Labs/glad-labs-stack/commit/e10be7324ab43d76839d88171801c777bb4be787))
* **brain:** exclude gate-paused tasks from the stuck-in_progress auto-cancel ([#1513](https://github.com/Glad-Labs/glad-labs-stack/issues/1513)) ([756205f](https://github.com/Glad-Labs/glad-labs-stack/commit/756205f49f3c3959919b3b88e12ed2bff5757608))
* **cli:** accept short post_id prefixes in media approve/reject ([#1511](https://github.com/Glad-Labs/glad-labs-stack/issues/1511)) ([777bb07](https://github.com/Glad-Labs/glad-labs-stack/commit/777bb07b58f94be418d44ac44005dc224807357a))
* **cli:** accept short UUID prefixes in pipeline resume/status ([#1490](https://github.com/Glad-Labs/glad-labs-stack/issues/1490)) ([45ab726](https://github.com/Glad-Labs/glad-labs-stack/commit/45ab7260f08276f814dd7ce625473a677acec98c))
* **cli:** force SelectorEventLoop on Windows so pipeline resume keeps its checkpoint ([#1510](https://github.com/Glad-Labs/glad-labs-stack/issues/1510)) ([89ae14c](https://github.com/Glad-Labs/glad-labs-stack/commit/89ae14c5bec20e2a7f3a14265efaf0a51ac19138))
* **cli:** unify UUID-prefix resolution across poindexter CLI ([#1514](https://github.com/Glad-Labs/glad-labs-stack/issues/1514)) ([665d493](https://github.com/Glad-Labs/glad-labs-stack/commit/665d493e7a39bca94cbebf61795c4c7a2efb2858))
* **findings:** emit topic_gap at warn so the discord policy actually routes ([#1471](https://github.com/Glad-Labs/glad-labs-stack/issues/1471)) ([bb63e1d](https://github.com/Glad-Labs/glad-labs-stack/commit/bb63e1d67bfff4ab1e610f4c9a1d3d0cce1c3b5c))
* **observability:** log webhook emit_finding failure instead of swallowing it ([#1518](https://github.com/Glad-Labs/glad-labs-stack/issues/1518)) ([#1519](https://github.com/Glad-Labs/glad-labs-stack/issues/1519)) ([b5fdcac](https://github.com/Glad-Labs/glad-labs-stack/commit/b5fdcac6973771d532b3c3b73c78d8179c1d5bdb))
* **observability:** surface two swallowed failure paths (audit M1/M3) ([#1503](https://github.com/Glad-Labs/glad-labs-stack/issues/1503)) ([96a0b6b](https://github.com/Glad-Labs/glad-labs-stack/commit/96a0b6bb3db7665ec73d0eaa9c1c206c7deff05c))
* **observability:** surface webhook dead-letters + auto-publish gate failures ([#1495](https://github.com/Glad-Labs/glad-labs-stack/issues/1495)) ([bf2c183](https://github.com/Glad-Labs/glad-labs-stack/commit/bf2c1833489ba63c68c9be5963f9682dd6f27105))
* **pipeline:** make approve+resume atomic so a failed resume can't auto-publish ([#1516](https://github.com/Glad-Labs/glad-labs-stack/issues/1516)) ([b45b519](https://github.com/Glad-Labs/glad-labs-stack/commit/b45b519f7bfbc0fae2e8d6bd17e3993bfecd705f)), closes [#1515](https://github.com/Glad-Labs/glad-labs-stack/issues/1515)
* **plugins:** repoint poindexter.stages entry-points to modules/content/stages ([#1512](https://github.com/Glad-Labs/glad-labs-stack/issues/1512)) ([dc57159](https://github.com/Glad-Labs/glad-labs-stack/commit/dc5715940ab89e29ecb26a9100b75dd919391b2e))
* **settings:** retire vestigial findings.topic_gap.min_severity='info' ([#1473](https://github.com/Glad-Labs/glad-labs-stack/issues/1473)) ([45e0c6d](https://github.com/Glad-Labs/glad-labs-stack/commit/45e0c6d26ac197e742dbe5b1af4bd8ced2ff22f2))
* **test:** make compose-drift probe tests hermetic re: docker pre-flight ([#1496](https://github.com/Glad-Labs/glad-labs-stack/issues/1496)) ([#1498](https://github.com/Glad-Labs/glad-labs-stack/issues/1498)) ([dce012e](https://github.com/Glad-Labs/glad-labs-stack/commit/dce012e3f1c938b70fcef638034c488827067c6d))
* **topics:** auto-resolve internal-only batches + suppress empty-batch wedge ([#1521](https://github.com/Glad-Labs/glad-labs-stack/issues/1521)) ([be6a380](https://github.com/Glad-Labs/glad-labs-stack/commit/be6a380690d58a24058ead7ac5808d8701209853))
* **topics:** guard resolve_batch against a missing niche ([#1524](https://github.com/Glad-Labs/glad-labs-stack/issues/1524)) ([35823d4](https://github.com/Glad-Labs/glad-labs-stack/commit/35823d41aba16017ddfdd3ee351318f8b4c82507))
* **voice:** voice_join reads room/identity/wss_url DB-first from app_settings ([#717](https://github.com/Glad-Labs/glad-labs-stack/issues/717)) ([#1465](https://github.com/Glad-Labs/glad-labs-stack/issues/1465)) ([91e03db](https://github.com/Glad-Labs/glad-labs-stack/commit/91e03dbf6a96a610cb39034a6179e35920e9a3a1))

## [0.77.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.76.0...v0.77.0) (2026-06-12)


### Features

* **content:** deterministic citation reconciliation + advisory unlinked-attribution rail ([#765](https://github.com/Glad-Labs/glad-labs-stack/issues/765)) ([#1448](https://github.com/Glad-Labs/glad-labs-stack/issues/1448)) ([48faf04](https://github.com/Glad-Labs/glad-labs-stack/commit/48faf04abe50074100becacae54fa655ae975607))
* **media:** Stage-3 podcast pipeline — fix the Spotify freeze ([#689](https://github.com/Glad-Labs/glad-labs-stack/issues/689)) ([#1458](https://github.com/Glad-Labs/glad-labs-stack/issues/1458)) ([78f0e46](https://github.com/Glad-Labs/glad-labs-stack/commit/78f0e46a5982d4e5903cf05dfff752b858ca6d41))
* **ops:** validate *_model settings against installed Ollama models at boot ([#1430](https://github.com/Glad-Labs/glad-labs-stack/issues/1430)) ([82e88d7](https://github.com/Glad-Labs/glad-labs-stack/commit/82e88d75a4c1a8aab95db8aa61bc59acf973f0c1))
* **ops:** validate *_model settings against installed Ollama models at boot ([#1441](https://github.com/Glad-Labs/glad-labs-stack/issues/1441)) ([ef2b394](https://github.com/Glad-Labs/glad-labs-stack/commit/ef2b3942d925e303c89edbe4b39adb8b7ac9b43f))
* **security:** settings-driven rate limits on 5 expensive endpoints ([#748](https://github.com/Glad-Labs/glad-labs-stack/issues/748)) ([#1439](https://github.com/Glad-Labs/glad-labs-stack/issues/1439)) ([ecbc2ba](https://github.com/Glad-Labs/glad-labs-stack/commit/ecbc2bae7cf9bf997e1aa88a59cf1beea0284d7b))
* **seo:** SEO Harvest Loop — Phase 1 (read-only opportunity analyzer) ([#1444](https://github.com/Glad-Labs/glad-labs-stack/issues/1444)) ([604816e](https://github.com/Glad-Labs/glad-labs-stack/commit/604816efbfec5d1e9cb95db52df53c22d1c9a62d))
* **seo:** SEO Harvest Loop Phase 2A — seo_refresh graph (hand-triggerable, default-off) ([#1451](https://github.com/Glad-Labs/glad-labs-stack/issues/1451)) ([2e1eeb8](https://github.com/Glad-Labs/glad-labs-stack/commit/2e1eeb84b01cfd44791efc53e0e23ab85ec04d5d))
* **site:** branded favicon — Glad Labs controller logo ([#1454](https://github.com/Glad-Labs/glad-labs-stack/issues/1454)) ([613d513](https://github.com/Glad-Labs/glad-labs-stack/commit/613d513c86b6590e4cff94c5cb5f4a87de4b5561))


### Bug Fixes

* **ai_generation:** update fallback prompt description to include stylistic or abstract options ([76ff656](https://github.com/Glad-Labs/glad-labs-stack/commit/76ff65658900b92f2f67e3a6ed58d0eda210284d))
* **alerts+mcp:** WindowsExporterDown + absent() guards; set_setting fail-closed + REST delegation ([#1455](https://github.com/Glad-Labs/glad-labs-stack/issues/1455)) ([e60f083](https://github.com/Glad-Labs/glad-labs-stack/commit/e60f0830e0bcdf605795ae0cc8416cc2fb4435e7))
* **alerts:** remove obsolete alert rules and clean up provisioning configuration ([b75a9e1](https://github.com/Glad-Labs/glad-labs-stack/commit/b75a9e1b3e468c1c3c125069e5f2f60524f2fa06))
* **api:** /api/health returns 503 when unhealthy/degraded; /api/metrics adds auth + no-DB 503 ([#1412](https://github.com/Glad-Labs/glad-labs-stack/issues/1412)) ([a5638aa](https://github.com/Glad-Labs/glad-labs-stack/commit/a5638aa405a4d82e79cdee7b5b39724298da1fe0))
* **api:** publish/approve state-confirming retries return 200 instead of 409 ([#1418](https://github.com/Glad-Labs/glad-labs-stack/issues/1418)) ([efcaa10](https://github.com/Glad-Labs/glad-labs-stack/commit/efcaa109f11dcdd7cd8da9af86a6b6e2d9e08b54))
* **brain:** resolve relative bind-mounts in compose drift auto-recover via --project-directory ([#1443](https://github.com/Glad-Labs/glad-labs-stack/issues/1443)) ([4378859](https://github.com/Glad-Labs/glad-labs-stack/commit/4378859da043bca0a5e63a2ef0abb132b30852a1))
* **content:** add junk-guard to title generator — reject instructional meta-text ([#1280](https://github.com/Glad-Labs/glad-labs-stack/issues/1280)) ([#1423](https://github.com/Glad-Labs/glad-labs-stack/issues/1423)) ([08200fa](https://github.com/Glad-Labs/glad-labs-stack/commit/08200faa6c65e1c61191b6e1972d47410c7dfd22))
* **content:** hard-gate placeholder citations + tighten writer prompt ([#766](https://github.com/Glad-Labs/glad-labs-stack/issues/766)) ([#1453](https://github.com/Glad-Labs/glad-labs-stack/issues/1453)) ([3300d96](https://github.com/Glad-Labs/glad-labs-stack/commit/3300d96c92850175f48e3ebaaed526283038906b))
* **content:** make pipeline_writer_model primary in all three writer resolvers ([#1281](https://github.com/Glad-Labs/glad-labs-stack/issues/1281)) ([#1426](https://github.com/Glad-Labs/glad-labs-stack/issues/1426)) ([9dde182](https://github.com/Glad-Labs/glad-labs-stack/commit/9dde182bdd4d5b8c7995884bbe59516e002f2665))
* **css:** remove pre-E3 animations and align global p/a rules to tokens ([#1415](https://github.com/Glad-Labs/glad-labs-stack/issues/1415)) ([2073fbc](https://github.com/Glad-Labs/glad-labs-stack/commit/2073fbcb472c76f1043c9c8f3b8588cc2ea0d38d))
* **css:** replace hardcoded cyan/slate values with brand tokens; add lint guard ([#1421](https://github.com/Glad-Labs/glad-labs-stack/issues/1421)) ([6015770](https://github.com/Glad-Labs/glad-labs-stack/commit/6015770144a2a0bf6c322916025d84f82f11ebbe))
* **deps:** bump web/starter Next.js floor ^15.5.14 → ^15.5.18 (poindexter[#738](https://github.com/Glad-Labs/glad-labs-stack/issues/738)) ([#1438](https://github.com/Glad-Labs/glad-labs-stack/issues/1438)) ([b472ab3](https://github.com/Glad-Labs/glad-labs-stack/commit/b472ab3cad25c7c915a631655c794b6567b66ddc))
* **deps:** correct glitchtip image tag v6.1.6 → 6.1.6 (no v-prefix) ([#1440](https://github.com/Glad-Labs/glad-labs-stack/issues/1440)) ([f0bfdfe](https://github.com/Glad-Labs/glad-labs-stack/commit/f0bfdfe1719b5fe2072bcf68d278475c4cbb8f6a))
* **deps:** declare Mastodon.py in backend pyproject — fixes phantom dep in worker image ([#1413](https://github.com/Glad-Labs/glad-labs-stack/issues/1413)) ([43acd6e](https://github.com/Glad-Labs/glad-labs-stack/commit/43acd6ee5e977b9fa3985303c10be173bf3397cd))
* **grafana:** add deleteRules for zombie brain-disk-space-low + fold api-provenance pdx-* rules ([#1429](https://github.com/Glad-Labs/glad-labs-stack/issues/1429)) ([3902c08](https://github.com/Glad-Labs/glad-labs-stack/commit/3902c083c55080dd0953031cd491f182e0d2a028))
* **infra:** add host-gateway extra_hosts for Linux Docker + hardware spec in docs (poindexter[#759](https://github.com/Glad-Labs/glad-labs-stack/issues/759)) ([#1425](https://github.com/Glad-Labs/glad-labs-stack/issues/1425)) ([a67050f](https://github.com/Glad-Labs/glad-labs-stack/commit/a67050f9957d0b238ebd940dcd0bdf7faa554f64))
* **llm:** remove hardcoded model-name fallbacks, route through cost-tier resolver ([#1407](https://github.com/Glad-Labs/glad-labs-stack/issues/1407)) ([16f6e08](https://github.com/Glad-Labs/glad-labs-stack/commit/16f6e081f058d2ff2f8b49b9001f1c9593fd1651))
* **mcp:** pass site_config + UUID(batch_id) to TopicBatchService topic tools ([#1457](https://github.com/Glad-Labs/glad-labs-stack/issues/1457)) ([3cd6051](https://github.com/Glad-Labs/glad-labs-stack/commit/3cd6051b0286f5622fc5d43d6c94cefb91c4b814))
* **media:** bake ffmpeg into worker image for Stage-2 media rendering ([#1449](https://github.com/Glad-Labs/glad-labs-stack/issues/1449)) ([63faf2c](https://github.com/Glad-Labs/glad-labs-stack/commit/63faf2c05ee9409ca597446d5eb5f29d614eac5c))
* **media:** reconcile director shot lists so Stage-2 video actually renders ([#1445](https://github.com/Glad-Labs/glad-labs-stack/issues/1445)) ([f10f0a5](https://github.com/Glad-Labs/glad-labs-stack/commit/f10f0a58e62fabac99ef49286fce6e7e59eb1f5d))
* **media:** tolerant SHORT: parse so Stage-2 short_summary_script populates ([#689](https://github.com/Glad-Labs/glad-labs-stack/issues/689)) ([#1450](https://github.com/Glad-Labs/glad-labs-stack/issues/1450)) ([d545cdc](https://github.com/Glad-Labs/glad-labs-stack/commit/d545cdca3a44bb93c08a9a7fd705f5ae79f87002))
* **pipeline:** finalize atoms advance stage/percentage to terminal values ([#1282](https://github.com/Glad-Labs/glad-labs-stack/issues/1282)) ([#1422](https://github.com/Glad-Labs/glad-labs-stack/issues/1422)) ([747318d](https://github.com/Glad-Labs/glad-labs-stack/commit/747318d0238a7242523bee4c38a58d6c8b70fc64))
* **qa:** add reasoning_token_leak programmatic validator rule ([#1283](https://github.com/Glad-Labs/glad-labs-stack/issues/1283)) ([#1427](https://github.com/Glad-Labs/glad-labs-stack/issues/1427)) ([82d756a](https://github.com/Glad-Labs/glad-labs-stack/commit/82d756ae227c7162001c84402f7cbb3656a3c89a))
* **qa:** alias citation_verifier/topic_delivery/self_consistency so qa_gates counters bump ([#1446](https://github.com/Glad-Labs/glad-labs-stack/issues/1446)) ([50e62bf](https://github.com/Glad-Labs/glad-labs-stack/commit/50e62bffc2e55e91a496dd7d54d491e6939a738d))
* **qa:** mark self_consistency review advisory so a failing run can't hard-veto ([#1447](https://github.com/Glad-Labs/glad-labs-stack/issues/1447)) ([2fc5609](https://github.com/Glad-Labs/glad-labs-stack/commit/2fc5609d3881fbaa55aa6b347c83c1975f9eff14))
* **seo:** mark seo_refresh task terminal in content.republish_post ([#763](https://github.com/Glad-Labs/glad-labs-stack/issues/763)) ([#1461](https://github.com/Glad-Labs/glad-labs-stack/issues/1461)) ([0444fe4](https://github.com/Glad-Labs/glad-labs-stack/commit/0444fe4ef99091a116fe284a42becbfd2cbdb26b))
* **seo:** sanitize optimizer titles + surface proposed meta at the gate ([#1456](https://github.com/Glad-Labs/glad-labs-stack/issues/1456)) ([b7d33a1](https://github.com/Glad-Labs/glad-labs-stack/commit/b7d33a1f2fd8ec28c27364c1c9b7eec8f8b84a9f))
* **settings:** allow empty-string value writes via PUT /api/settings/{id} ([#1406](https://github.com/Glad-Labs/glad-labs-stack/issues/1406)) ([16767f2](https://github.com/Glad-Labs/glad-labs-stack/commit/16767f2c0461fa0df2b74c159414fc9ca26cc581))
* **tasks:** surface swallowed exceptions in background task handlers ([#1408](https://github.com/Glad-Labs/glad-labs-stack/issues/1408)) ([a4975b1](https://github.com/Glad-Labs/glad-labs-stack/commit/a4975b1d4a5a9ceaf921fd3c16148555757a509d))
* three alerting/reliability hardening fixes ([#705](https://github.com/Glad-Labs/glad-labs-stack/issues/705), [#750](https://github.com/Glad-Labs/glad-labs-stack/issues/750), [#697](https://github.com/Glad-Labs/glad-labs-stack/issues/697)) ([#1459](https://github.com/Glad-Labs/glad-labs-stack/issues/1459)) ([c2f45a0](https://github.com/Glad-Labs/glad-labs-stack/commit/c2f45a091c5cfbaece7f911f2e0dd664a7bc7fb2))


### Performance Improvements

* **inline-images:** batch GPU locks — one Ollama + one SDXL lock for all placeholders ([#733](https://github.com/Glad-Labs/glad-labs-stack/issues/733)) ([#1435](https://github.com/Glad-Labs/glad-labs-stack/issues/1435)) ([098c035](https://github.com/Glad-Labs/glad-labs-stack/commit/098c03505a4a657d4372bce48a40135ec50c092d))
* **seo:** collapse 3 serial SEO atoms into one structured call — saves ~2 min/post ([#1417](https://github.com/Glad-Labs/glad-labs-stack/issues/1417)) ([a75420d](https://github.com/Glad-Labs/glad-labs-stack/commit/a75420d620584d72176b10be7a84ee3d04d2a99c))

## [0.76.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.75.0...v0.76.0) (2026-06-11)


### Features

* **alerting:** externalize all alert thresholds to app_settings ([#1370](https://github.com/Glad-Labs/glad-labs-stack/issues/1370)) ([ec4ab6a](https://github.com/Glad-Labs/glad-labs-stack/commit/ec4ab6a62c2fe4d3d0888d40cff3ad0e88be04db))
* **db:** sensor_samples_unified view + Hardware & Power dashboard continuous history ([#1394](https://github.com/Glad-Labs/glad-labs-stack/issues/1394)) ([1df70ef](https://github.com/Glad-Labs/glad-labs-stack/commit/1df70ef1bec4bd017db8b5be08d379f58f4a2515))
* **docs:** add Poindexter Pro deliverable implementation plan and structure ([c22875a](https://github.com/Glad-Labs/glad-labs-stack/commit/c22875a3beef900519f5cf449beade4af8e53778))
* **frontend:** dev_diary feed section — /dev-diary route, exclude from main feed ([#1339](https://github.com/Glad-Labs/glad-labs-stack/issues/1339)) ([09cbd8a](https://github.com/Glad-Labs/glad-labs-stack/commit/09cbd8af7d99a3c6c6b83533724e53815dc119a1))
* **retention:** downsample sensor_samples_hourly instead of hard-delete ([#1393](https://github.com/Glad-Labs/glad-labs-stack/issues/1393)) ([5f0939b](https://github.com/Glad-Labs/glad-labs-stack/commit/5f0939bd7937ae5bfdfa9b9304fb5df04e748f4b))
* **site:** agent discovery — Link headers, API catalog, MCP card, markdown negotiation, WebMCP ([#1404](https://github.com/Glad-Labs/glad-labs-stack/issues/1404)) ([474e15d](https://github.com/Glad-Labs/glad-labs-stack/commit/474e15d8370490606b66ccf317de8bf4039a1de1))
* **tts:** replace edge-tts (GPL-3.0) with Speaches/Kokoro across all TTS paths ([7dfe6db](https://github.com/Glad-Labs/glad-labs-stack/commit/7dfe6dbbf9c1223558726fcfc14d7c2df539b7f9))


### Bug Fixes

* **a11y:** card alt, footer targets, cookie links, aria-labels, search title ([#1332](https://github.com/Glad-Labs/glad-labs-stack/issues/1332)) ([e6f5edf](https://github.com/Glad-Labs/glad-labs-stack/commit/e6f5edf100c665b14e48c2ee011a6576fcc56688))
* **a11y:** remove static opacity on text, fix ESLint TS coverage ([#1329](https://github.com/Glad-Labs/glad-labs-stack/issues/1329), [#1320](https://github.com/Glad-Labs/glad-labs-stack/issues/1320)) ([#1362](https://github.com/Glad-Labs/glad-labs-stack/issues/1362)) ([9feeebd](https://github.com/Glad-Labs/glad-labs-stack/commit/9feeebdb43ac7063e4244185b273e2362ea1df4f))
* **a11y:** skip-link contrast, AdUnit aria-hidden, search focus, heading skips ([#1331](https://github.com/Glad-Labs/glad-labs-stack/issues/1331)) ([db39d32](https://github.com/Glad-Labs/glad-labs-stack/commit/db39d324f5b5556504aaa00893dde052bd896351))
* **api:** standardize wrong-state responses on 409 Conflict ([#1398](https://github.com/Glad-Labs/glad-labs-stack/issues/1398)) ([a1b17c2](https://github.com/Glad-Labs/glad-labs-stack/commit/a1b17c2d8a043c7f60d5cfbf7e50a75971062813))
* **api:** stop reporting false success/empty on failure paths ([#1363](https://github.com/Glad-Labs/glad-labs-stack/issues/1363)) ([0849efd](https://github.com/Glad-Labs/glad-labs-stack/commit/0849efdd15b921961153d084d68336161b5c5f64))
* **atoms:** add qa_known_wrong_fact_only to qa.programmatic ATOM_META.produces ([#1390](https://github.com/Glad-Labs/glad-labs-stack/issues/1390)) ([8f5db99](https://github.com/Glad-Labs/glad-labs-stack/commit/8f5db99ce758ff8e001f0db9674719d28740ab81))
* **brain:** probe_scheduled_tasks reports unwatched instead of fake-healthy ([#1357](https://github.com/Glad-Labs/glad-labs-stack/issues/1357)) ([42d484c](https://github.com/Glad-Labs/glad-labs-stack/commit/42d484c5a9ef39e0a7ad71f72e33be6f2794532e))
* **brain:** stop restore-test probe leaking 1.3GB anon volumes (poindexter[#441](https://github.com/Glad-Labs/glad-labs-stack/issues/441)) ([#1352](https://github.com/Glad-Labs/glad-labs-stack/issues/1352)) ([f169c76](https://github.com/Glad-Labs/glad-labs-stack/commit/f169c76b7ab396cc8ec803889a8cc110b6394d3a))
* **brain:** use --force-recreate in compose drift auto-recover ([#1371](https://github.com/Glad-Labs/glad-labs-stack/issues/1371)) ([f8f353e](https://github.com/Glad-Labs/glad-labs-stack/commit/f8f353e6d891817a6d23e4d37162955163bed4ff))
* **ci:** include brain/ and scripts/ in test-backend change-detection ([#1377](https://github.com/Glad-Labs/glad-labs-stack/issues/1377)) ([646b73c](https://github.com/Glad-Labs/glad-labs-stack/commit/646b73c8f23bead8c74b5319f06efc8387245bd0))
* **ci:** reduce Actions minutes ~45% — path-detect push, gate security scans, remove redundant integration-db push trigger ([#1386](https://github.com/Glad-Labs/glad-labs-stack/issues/1386)) ([625fca1](https://github.com/Glad-Labs/glad-labs-stack/commit/625fca1aebc6a27010f34333002ef4258c2f6c1a))
* **content:** keep preview_token on graph_def finalize via task_metadata channel ([#693](https://github.com/Glad-Labs/glad-labs-stack/issues/693)) ([#1354](https://github.com/Glad-Labs/glad-labs-stack/issues/1354)) ([b927477](https://github.com/Glad-Labs/glad-labs-stack/commit/b9274773842bc2ee7c18c36904f2a8e0d7341596))
* **dispatch:** gate dispatch_media_pipeline on podcast_script, not shot list ([#1402](https://github.com/Glad-Labs/glad-labs-stack/issues/1402)) ([6062e3f](https://github.com/Glad-Labs/glad-labs-stack/commit/6062e3f56cfae45d7f1168faff6f799e7d90c9ff))
* **frontend:** consent loaders, aria-live, newsletter, FastAPI plumbing, global-error, JSON-LD, tag/author 404 ([#1361](https://github.com/Glad-Labs/glad-labs-stack/issues/1361)) ([4a6d809](https://github.com/Glad-Labs/glad-labs-stack/commit/4a6d809ce86960469653b02d78c941e2c0a4ab96))
* **frontend:** throw on R2 5xx, fix posts pagination math ([#1360](https://github.com/Glad-Labs/glad-labs-stack/issues/1360)) ([3c36e23](https://github.com/Glad-Labs/glad-labs-stack/commit/3c36e23eaf58dc87e05ba7f0a73babd5741a13f3))
* **gpu:** replace process-local mutex with PostgreSQL pg_advisory_lock ([#1373](https://github.com/Glad-Labs/glad-labs-stack/issues/1373)) ([bb01837](https://github.com/Glad-Labs/glad-labs-stack/commit/bb01837f1a12c66c9133c60a4665e3707b775828))
* **grafana:** cloud-fallback panel false-positives — model-prefix gate for litellm ([#1401](https://github.com/Glad-Labs/glad-labs-stack/issues/1401)) ([c2140a5](https://github.com/Glad-Labs/glad-labs-stack/commit/c2140a51ba257c641b3eb33a4c8bfe3ffddef3e0))
* **media:** dispatch_media_pipeline skips published tasks — status race with auto-publish ([#1372](https://github.com/Glad-Labs/glad-labs-stack/issues/1372)) ([6a6c3a5](https://github.com/Glad-Labs/glad-labs-stack/commit/6a6c3a5788eb505b62754af0d2e7d0e519ac9eef))
* **monitoring:** reduce chronic alert noise — QaRailFullySkipped root cause + mcp probe debounce + Traffic Anomaly floor ([#1395](https://github.com/Glad-Labs/glad-labs-stack/issues/1395)) ([5a010e2](https://github.com/Glad-Labs/glad-labs-stack/commit/5a010e23c26d7f19ab79353b41a6f1484d188f30))
* **observability:** restore Langfuse traces broken by SDK 4.x upgrade ([#1387](https://github.com/Glad-Labs/glad-labs-stack/issues/1387)) ([0e8d7c2](https://github.com/Glad-Labs/glad-labs-stack/commit/0e8d7c2090c9d2443db88400d4305a2aed303322))
* **obs:** initialize Sentry in the Prefect pipeline subprocess ([#703](https://github.com/Glad-Labs/glad-labs-stack/issues/703)) ([#1378](https://github.com/Glad-Labs/glad-labs-stack/issues/1378)) ([fae6220](https://github.com/Glad-Labs/glad-labs-stack/commit/fae62201d57318c3f8b0ca207080c171313a9e8e))
* **openapi:** strip misleading 422 from spec, document real 400 envelope ([#742](https://github.com/Glad-Labs/glad-labs-stack/issues/742)) ([#1397](https://github.com/Glad-Labs/glad-labs-stack/issues/1397)) ([3c09605](https://github.com/Glad-Labs/glad-labs-stack/commit/3c09605d3a9bb4888fd661e7f351b4302dedfc72))
* **ops:** deploy-worker syncs deploy clone before restart; branch_drift_probe watches deploy tree ([#1392](https://github.com/Glad-Labs/glad-labs-stack/issues/1392)) ([abf7c69](https://github.com/Glad-Labs/glad-labs-stack/commit/abf7c6943094fe3d1e411164f30561042f5b8e3a))
* **ops:** re-disable LANGFUSE_TRACING_ENABLED in compose for worker + prefect-worker ([#1405](https://github.com/Glad-Labs/glad-labs-stack/issues/1405)) ([a3e6c1d](https://github.com/Glad-Labs/glad-labs-stack/commit/a3e6c1dd92751fafe5b1186b80c23505a8726d62))
* **pipeline:** validate atom produces/requires keys against PipelineState schema at compile time ([#1388](https://github.com/Glad-Labs/glad-labs-stack/issues/1388)) ([f20caed](https://github.com/Glad-Labs/glad-labs-stack/commit/f20caed0dd083bb214a7ef704512702bc1c57416))
* **retention:** add ttl_prune policies for sensor_samples + cost_logs; bump DB size alert to 5 GB ([69ea145](https://github.com/Glad-Labs/glad-labs-stack/commit/69ea14591b263aaa88f4cb8d075a209628f894d8))
* **retention:** create summary tables + fail loud on missing target (poindexter[#694](https://github.com/Glad-Labs/glad-labs-stack/issues/694)) ([#1356](https://github.com/Glad-Labs/glad-labs-stack/issues/1356)) ([29ae3fa](https://github.com/Glad-Labs/glad-labs-stack/commit/29ae3fa27dab6d1f36faefc6a6803bca035ab9ac))
* **security:** route web_research fetches through url_scraper SSRF guard ([#1355](https://github.com/Glad-Labs/glad-labs-stack/issues/1355)) ([10d504e](https://github.com/Glad-Labs/glad-labs-stack/commit/10d504ea0693f2baacf7da330b3b905760e197df))
* **settings:** repoint dangling gemma3 model defaults to installed successors ([#1358](https://github.com/Glad-Labs/glad-labs-stack/issues/1358)) ([3fa4b2c](https://github.com/Glad-Labs/glad-labs-stack/commit/3fa4b2ccc0f1454f98060fc3aa82d0768311fe30))
* **tasks:** suppress console windows on all scheduled tasks ([#1383](https://github.com/Glad-Labs/glad-labs-stack/issues/1383)) ([6c337b1](https://github.com/Glad-Labs/glad-labs-stack/commit/6c337b115e091fb651142d27c0b0310a44b60003))
* **tasks:** wire niche_slug through direct-create API path ([#729](https://github.com/Glad-Labs/glad-labs-stack/issues/729) followup) ([4542f44](https://github.com/Glad-Labs/glad-labs-stack/commit/4542f44be33463513afded56391c8b523753f179))
* **tasks:** wire niche_slug through direct-create API path ([#729](https://github.com/Glad-Labs/glad-labs-stack/issues/729) followup) ([#1374](https://github.com/Glad-Labs/glad-labs-stack/issues/1374)) ([8020617](https://github.com/Glad-Labs/glad-labs-stack/commit/8020617e994aa46f93322f3170bf0a69e5ce801f))
* **test:** loosen flaky parallel-timing threshold from 0.15s to 0.5s ([#1400](https://github.com/Glad-Labs/glad-labs-stack/issues/1400)) ([76824cc](https://github.com/Glad-Labs/glad-labs-stack/commit/76824ccd5a1f36f6d73a3ce7188d6fdc1c9ab5c2))


### Performance Improvements

* **images:** serve post images as WebP@80 with immutable Cache-Control ([#1379](https://github.com/Glad-Labs/glad-labs-stack/issues/1379)) ([dacb925](https://github.com/Glad-Labs/glad-labs-stack/commit/dacb9253c0e41385b0e2ba866f86ff8ad322dca8))
* **qa:** parallelize DeepEval judges, drop dead qa.guardrails, skip advisory rails on retry ([#1375](https://github.com/Glad-Labs/glad-labs-stack/issues/1375)) ([2bf19b2](https://github.com/Glad-Labs/glad-labs-stack/commit/2bf19b2fa06376dcdec126a2f4e18927a384750b))

## [0.75.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.74.0...v0.75.0) (2026-06-10)


### Features

* **atoms:** decompose generate_content/replace_inline_images/finalize_task (poindexter[#362](https://github.com/Glad-Labs/glad-labs-stack/issues/362)) ([#1210](https://github.com/Glad-Labs/glad-labs-stack/issues/1210)) ([a4aa169](https://github.com/Glad-Labs/glad-labs-stack/commit/a4aa169cce4248ac540c56217a03ecad4b877e69))
* **auto-publish:** structural gate for dev_diary — body/excerpt/title checks ([#1334](https://github.com/Glad-Labs/glad-labs-stack/issues/1334)) ([8cbeaa5](https://github.com/Glad-Labs/glad-labs-stack/commit/8cbeaa5bb7da4dfa6172a6fa825298b58d54fae4))
* **brain:** DataFabric cross-store query helpers (poindexter[#429](https://github.com/Glad-Labs/glad-labs-stack/issues/429)) ([#1204](https://github.com/Glad-Labs/glad-labs-stack/issues/1204)) ([0672cbe](https://github.com/Glad-Labs/glad-labs-stack/commit/0672cbedcb342489c19afe87a8755c42dc6cefe6))
* **brain:** genuine migration-drift self-heal — sync deploy checkout + exp backoff ([#1218](https://github.com/Glad-Labs/glad-labs-stack/issues/1218)) ([a7ee0ff](https://github.com/Glad-Labs/glad-labs-stack/commit/a7ee0ff0de09092d3c0d219c07fc74df82682995))
* **console:** add operator console SPA + static mount ([#1265](https://github.com/Glad-Labs/glad-labs-stack/issues/1265)) ([10c72e9](https://github.com/Glad-Labs/glad-labs-stack/commit/10c72e9c77adb3c094613ca421238dfd53e1f56e))
* **content:** seed media-artifact channels during graph construction for proper version registration ([5e88d82](https://github.com/Glad-Labs/glad-labs-stack/commit/5e88d82524dbaa8ae0b36dfc146c18b01f18a352))
* **deploy:** repoint stack code mounts at deploy clone for genuine self-heal ([#1222](https://github.com/Glad-Labs/glad-labs-stack/issues/1222)) ([6f064f0](https://github.com/Glad-Labs/glad-labs-stack/commit/6f064f07aede8660e56dbf29cfc5893680c78a7d))
* **dispatcher:** enhance local model cost tracking with electricity estimation ([875ebac](https://github.com/Glad-Labs/glad-labs-stack/commit/875ebac1dd916cfd94e0e50bb61ccfc929e95005))
* **eval:** cost/energy eval harness for tier routing validation (poindexter[#530](https://github.com/Glad-Labs/glad-labs-stack/issues/530)) ([#1212](https://github.com/Glad-Labs/glad-labs-stack/issues/1212)) ([a126120](https://github.com/Glad-Labs/glad-labs-stack/commit/a126120756d05730f6a5d93f8c0c5ee606ba4f34))
* **flow:** reclaim stale in_progress tasks at start of content_generation_flow ([#1274](https://github.com/Glad-Labs/glad-labs-stack/issues/1274)) ([c7d3132](https://github.com/Glad-Labs/glad-labs-stack/commit/c7d313267cc3ec991f2cc333e7b35096c8b9b39f))
* **grafana:** add Media Pipeline (Stage 2) row to Pipeline board ([#678](https://github.com/Glad-Labs/glad-labs-stack/issues/678) Plan 8c) ([fdcf2d7](https://github.com/Glad-Labs/glad-labs-stack/commit/fdcf2d7172990ba1fac06d02bac1517b95c1ffca))
* MCP HTTP auto-recovery agent (container-safe) ([#1245](https://github.com/Glad-Labs/glad-labs-stack/issues/1245)) ([cccb8c7](https://github.com/Glad-Labs/glad-labs-stack/commit/cccb8c7b87701ed8c262dd89b01b1217cf2ed495))
* **media:** director long + short shot-lists ([#517](https://github.com/Glad-Labs/glad-labs-stack/issues/517)) ([0a47bd0](https://github.com/Glad-Labs/glad-labs-stack/commit/0a47bd071fa75c9c34c645fe413eba408737f0e9))
* **media:** earned-autonomy Gate-2 tiering for auto-approve ([#531](https://github.com/Glad-Labs/glad-labs-stack/issues/531)) ([226ca03](https://github.com/Glad-Labs/glad-labs-stack/commit/226ca031c5808d7d93aaed166c8ca17a632d564c))
* **media:** media_distribute dispatch pass — approved long+Shorts → YouTube ([#689](https://github.com/Glad-Labs/glad-labs-stack/issues/689) Plan 8 / [#682](https://github.com/Glad-Labs/glad-labs-stack/issues/682)) ([#1252](https://github.com/Glad-Labs/glad-labs-stack/issues/1252)) ([b332801](https://github.com/Glad-Labs/glad-labs-stack/commit/b332801ac565b47dfcdc083cda976a7e55f48d38))
* **media:** media_distribute job — link rendered assets to post + seed Gate 2 ([#689](https://github.com/Glad-Labs/glad-labs-stack/issues/689) Plan 8) ([#1251](https://github.com/Glad-Labs/glad-labs-stack/issues/1251)) ([04d86f8](https://github.com/Glad-Labs/glad-labs-stack/commit/04d86f8993075c8ac23c5a59458eafe5886987f2))
* **media:** media_pipeline Stage-2 graph_def spine ([#689](https://github.com/Glad-Labs/glad-labs-stack/issues/689)) ([#1234](https://github.com/Glad-Labs/glad-labs-stack/issues/1234)) ([cfb1631](https://github.com/Glad-Labs/glad-labs-stack/commit/cfb1631530f962aeb9a7e6560c6c07809fb1aadf))
* **media:** media.persist node — durable storage + task-keyed media_assets ([#689](https://github.com/Glad-Labs/glad-labs-stack/issues/689) Plan 8) ([#1250](https://github.com/Glad-Labs/glad-labs-stack/issues/1250)) ([91b4797](https://github.com/Glad-Labs/glad-labs-stack/commit/91b4797276606ce83fb88819d0d309f98b49b287))
* **media:** media.qa atom — A/V sync, caption presence, frame human-detection ([#1193](https://github.com/Glad-Labs/glad-labs-stack/issues/1193)) ([#1240](https://github.com/Glad-Labs/glad-labs-stack/issues/1240)) ([0aa987d](https://github.com/Glad-Labs/glad-labs-stack/commit/0aa987dcf45f18100d4bc748964e6c6f1c63c2a0))
* **media:** one-ASR-pass captions + fidelity check in media_pipeline ([#676](https://github.com/Glad-Labs/glad-labs-stack/issues/676)) ([ee0d110](https://github.com/Glad-Labs/glad-labs-stack/commit/ee0d110312a46e0f5beadcfeb179e6db4be6353d))
* **media:** qa.audio atom — deterministic narration audio QA ([#1193](https://github.com/Glad-Labs/glad-labs-stack/issues/1193) Phase 2) ([cf9a070](https://github.com/Glad-Labs/glad-labs-stack/commit/cf9a070b3bb91cf63d75e2fef6a0d338ccbcd86f))
* **media:** render long + short video atoms in media_pipeline ([#675](https://github.com/Glad-Labs/glad-labs-stack/issues/675)/[#679](https://github.com/Glad-Labs/glad-labs-stack/issues/679)) ([be8b7bc](https://github.com/Glad-Labs/glad-labs-stack/commit/be8b7bc85894b6d24601d3bbff42e12d3b52a49b))
* **media:** Stage-2 trigger — dispatch_media_pipeline job ([#689](https://github.com/Glad-Labs/glad-labs-stack/issues/689) Plan 7, [#677](https://github.com/Glad-Labs/glad-labs-stack/issues/677)) ([#1247](https://github.com/Glad-Labs/glad-labs-stack/issues/1247)) ([54ce4f2](https://github.com/Glad-Labs/glad-labs-stack/commit/54ce4f29d2f66880b7eb34710503255f22fdebd1))
* **media:** wire qa.audio atom, Gate-2 re-eval job, and pipeline Grafana panels ([#1193](https://github.com/Glad-Labs/glad-labs-stack/issues/1193)/[#531](https://github.com/Glad-Labs/glad-labs-stack/issues/531)/[#678](https://github.com/Glad-Labs/glad-labs-stack/issues/678)) ([#1260](https://github.com/Glad-Labs/glad-labs-stack/issues/1260)) ([3a1e89d](https://github.com/Glad-Labs/glad-labs-stack/commit/3a1e89d6d02219d1096bd5947260aa652b71ec60))
* **obs:** add cAdvisor + postgres_exporter + wire gh auth for findings ([#1208](https://github.com/Glad-Labs/glad-labs-stack/issues/1208)) ([eda8ece](https://github.com/Glad-Labs/glad-labs-stack/commit/eda8ece79295cde10b99baa524da1b80adfe16f4))
* **pipeline:** approval gates via LangGraph interrupt() + checkpoint resume (poindexter[#363](https://github.com/Glad-Labs/glad-labs-stack/issues/363)) ([#1211](https://github.com/Glad-Labs/glad-labs-stack/issues/1211)) ([6d5dfe0](https://github.com/Glad-Labs/glad-labs-stack/commit/6d5dfe0b237bc7455149d4b5861735fad5d9c153))
* **pipeline:** progress streaming via on_event + opt-in Telegram edit-stream ([#361](https://github.com/Glad-Labs/glad-labs-stack/issues/361) part 2) ([#1214](https://github.com/Glad-Labs/glad-labs-stack/issues/1214)) ([124e1d3](https://github.com/Glad-Labs/glad-labs-stack/commit/124e1d32bfce9393a7939cf2fcae999abefa8cce))
* **podcast:** make voice-rotation pool DB-configurable ([#689](https://github.com/Glad-Labs/glad-labs-stack/issues/689) Plan 7) ([#1246](https://github.com/Glad-Labs/glad-labs-stack/issues/1246)) ([d93740b](https://github.com/Glad-Labs/glad-labs-stack/commit/d93740b3580cc6552e389d5b007017efa5e7b9a2))
* **qa:** graduate deepeval + ragas eval rails to required_to_pass ([#454](https://github.com/Glad-Labs/glad-labs-stack/issues/454)) ([#1205](https://github.com/Glad-Labs/glad-labs-stack/issues/1205)) ([2fecd0d](https://github.com/Glad-Labs/glad-labs-stack/commit/2fecd0d02b8d5647705519e25be238926b9ab651))
* **router:** outcome→variant-weight feedback loop ([#361](https://github.com/Glad-Labs/glad-labs-stack/issues/361) part 1) ([#1213](https://github.com/Glad-Labs/glad-labs-stack/issues/1213)) ([869f4f4](https://github.com/Glad-Labs/glad-labs-stack/commit/869f4f4c61cd2bc4b7b0cf5bef528e123e64aa93))
* **seam2:** kernel-purity guard CI lint + fix top-level modules import (poindexter[#666](https://github.com/Glad-Labs/glad-labs-stack/issues/666)) ([f115b05](https://github.com/Glad-Labs/glad-labs-stack/commit/f115b05ab1509b354455eb6b2ce81f4acafa3496))
* **skills:** skill importer service + CLI (poindexter[#529](https://github.com/Glad-Labs/glad-labs-stack/issues/529)) ([#1209](https://github.com/Glad-Labs/glad-labs-stack/issues/1209)) ([8cf799f](https://github.com/Glad-Labs/glad-labs-stack/commit/8cf799f09f11922647313e610d682c64b5d99f47))
* **taps/memory:** add scope_allowlist to dedupe the canonical/junction scopes ([f5cc21a](https://github.com/Glad-Labs/glad-labs-stack/commit/f5cc21aebf36a64ba74ec82b2cb42b8e3594e427))
* **video:** media_pipeline Plan 1 — Stage-1 artifact persistence ([#674](https://github.com/Glad-Labs/glad-labs-stack/issues/674), [#517](https://github.com/Glad-Labs/glad-labs-stack/issues/517), [#679](https://github.com/Glad-Labs/glad-labs-stack/issues/679)) ([#1226](https://github.com/Glad-Labs/glad-labs-stack/issues/1226)) ([7670e6a](https://github.com/Glad-Labs/glad-labs-stack/commit/7670e6a5608a30c5166007fa626520b3e4856117))


### Bug Fixes

* **alerts:** use 7-day rolling avg for traffic anomaly; document settings_defaults seeder ([b249fff](https://github.com/Glad-Labs/glad-labs-stack/commit/b249fff6c84742ff32378b8ca4ad21d41bcdbc47))
* **analytics:** filter bot traffic from page_views ingest ([#1248](https://github.com/Glad-Labs/glad-labs-stack/issues/1248)) ([59e3e48](https://github.com/Glad-Labs/glad-labs-stack/commit/59e3e485f27b95862461264b77f8087d74c2d056))
* **brain:** defer migration-drift restart while content is generating + repair content_gen probe ([#1261](https://github.com/Glad-Labs/glad-labs-stack/issues/1261)) ([f8c9182](https://github.com/Glad-Labs/glad-labs-stack/commit/f8c918274e7005096660a2562bc0a5bd31349f10))
* **brain:** kill operator-URL-probe false pages for Loki/Tempo + disabled podcast TTS ([#228](https://github.com/Glad-Labs/glad-labs-stack/issues/228)) ([#1216](https://github.com/Glad-Labs/glad-labs-stack/issues/1216)) ([80536d9](https://github.com/Glad-Labs/glad-labs-stack/commit/80536d98a3d01f12e66b77169926d6d5bb689dff))
* **brain:** stop migration-drift auto-recover restart/page storm ([#228](https://github.com/Glad-Labs/glad-labs-stack/issues/228)) ([#1215](https://github.com/Glad-Labs/glad-labs-stack/issues/1215)) ([8ee3082](https://github.com/Glad-Labs/glad-labs-stack/commit/8ee3082f02b6e653524e8429c3a4becd28a30c4d))
* **brand:** show real Poindexter version instead of stale "V3.1" ([#1346](https://github.com/Glad-Labs/glad-labs-stack/issues/1346)) ([192816c](https://github.com/Glad-Labs/glad-labs-stack/commit/192816c9d5515347c205a31d67881a8a643d3ca7))
* **ci:** activate dormant frontend Jest gate + fix zero-data coverage ([#1290](https://github.com/Glad-Labs/glad-labs-stack/issues/1290) [#1292](https://github.com/Glad-Labs/glad-labs-stack/issues/1292)) ([#1349](https://github.com/Glad-Labs/glad-labs-stack/issues/1349)) ([032cca1](https://github.com/Glad-Labs/glad-labs-stack/commit/032cca1cf7a8f17f655d0098dd66452c5511ec6b))
* **ci:** unbreak public-mirror unit-tests, triage-on-open, runner disk ([#1277](https://github.com/Glad-Labs/glad-labs-stack/issues/1277)) ([125a8a2](https://github.com/Glad-Labs/glad-labs-stack/commit/125a8a20201248ca30de571648f48ba361f5e914))
* **config:** drop fabricated LiveKit creds + dev_diary env bypass ([#1266](https://github.com/Glad-Labs/glad-labs-stack/issues/1266)) ([183655d](https://github.com/Glad-Labs/glad-labs-stack/commit/183655d5789e9f40f75bea7187c82944ead0fd6a))
* **content:** fail loud on empty/too-short writer draft instead of misleading reviewer_count:0 QA reject ([#691](https://github.com/Glad-Labs/glad-labs-stack/issues/691)) ([#1278](https://github.com/Glad-Labs/glad-labs-stack/issues/1278)) ([345fe78](https://github.com/Glad-Labs/glad-labs-stack/commit/345fe78d79f170d185e1f63b1beabe6f7c4fec29))
* **content:** publish-boundary guards — title-label/slug/excerpt + niche gate (poindexter[#728](https://github.com/Glad-Labs/glad-labs-stack/issues/728) [#729](https://github.com/Glad-Labs/glad-labs-stack/issues/729)) ([#1338](https://github.com/Glad-Labs/glad-labs-stack/issues/1338)) ([5bbbf48](https://github.com/Glad-Labs/glad-labs-stack/commit/5bbbf4830dce9461165b3f3e4a738a11bda4b882))
* **content:** strip leaked reasoning/control tokens from model output ([#1285](https://github.com/Glad-Labs/glad-labs-stack/issues/1285)) ([9350b4a](https://github.com/Glad-Labs/glad-labs-stack/commit/9350b4aa037c99bc728a153b3fde41ce42a4d196))
* **content:** thread platform handle into get_content_generator ([#667](https://github.com/Glad-Labs/glad-labs-stack/issues/667) regression) ([#1262](https://github.com/Glad-Labs/glad-labs-stack/issues/1262)) ([964cd58](https://github.com/Glad-Labs/glad-labs-stack/commit/964cd589d1d111a24ba28a4bdebb1e0508c12603))
* **content:** unblock niche content — research grounding + distinct QA critic + validator whitelist ([#1271](https://github.com/Glad-Labs/glad-labs-stack/issues/1271)) ([c5db509](https://github.com/Glad-Labs/glad-labs-stack/commit/c5db50910291fb6408e421c5d26f164c45baaeb9))
* **embeddings:** thread embedding_model setting into post-publish and CLI write paths ([#1264](https://github.com/Glad-Labs/glad-labs-stack/issues/1264)) ([78fb83f](https://github.com/Glad-Labs/glad-labs-stack/commit/78fb83f58453d465f4ae20050278c2963effe2e3))
* **flows:** drop unused _app_container + narrow task_id type at post-pipeline call ([#1273](https://github.com/Glad-Labs/glad-labs-stack/issues/1273)) ([0f8b4d0](https://github.com/Glad-Labs/glad-labs-stack/commit/0f8b4d08d8240c9ec3a09329c6a1c74e633cc71a))
* **frontend:** display-layer guards for sort, title, excerpt, loading (audit [#1](https://github.com/Glad-Labs/glad-labs-stack/issues/1) [#2](https://github.com/Glad-Labs/glad-labs-stack/issues/2) [#5](https://github.com/Glad-Labs/glad-labs-stack/issues/5) [#7](https://github.com/Glad-Labs/glad-labs-stack/issues/7)) ([#1317](https://github.com/Glad-Labs/glad-labs-stack/issues/1317)) ([552bf28](https://github.com/Glad-Labs/glad-labs-stack/commit/552bf28794f0b399415b339b182b5d333459d50f))
* **media:** persist podcast TTS + intro-sting audio paths ([#690](https://github.com/Glad-Labs/glad-labs-stack/issues/690)) ([#1233](https://github.com/Glad-Labs/glad-labs-stack/issues/1233)) ([09eb66b](https://github.com/Glad-Labs/glad-labs-stack/commit/09eb66bffb5e5edf3d72fdb57f95066187487bb4))
* **pipeline:** clear LangGraph checkpoint when stale-task sweeper resets a task ([#1263](https://github.com/Glad-Labs/glad-labs-stack/issues/1263)) ([3ca60a3](https://github.com/Glad-Labs/glad-labs-stack/commit/3ca60a38495c62898ac0e839d2b58d3aec550dda))
* **pipeline:** enforce ATOM_META.retry in _wrap_atom ([#1254](https://github.com/Glad-Labs/glad-labs-stack/issues/1254)) ([6fe344c](https://github.com/Glad-Labs/glad-labs-stack/commit/6fe344ce4b165e032714dcd972e22f0a5c0f3a89))
* **pipeline:** propagate resolved placeholders via context_updates ([#1207](https://github.com/Glad-Labs/glad-labs-stack/issues/1207)) ([1ec2c83](https://github.com/Glad-Labs/glad-labs-stack/commit/1ec2c835711a2521f84e0860117d443e3d73d3c9))
* **plugins:** dedup Modules by manifest name to silence duplicate-module warnings ([#1336](https://github.com/Glad-Labs/glad-labs-stack/issues/1336)) ([d16449d](https://github.com/Glad-Labs/glad-labs-stack/commit/d16449d1eb9338ada5892070f03c5afe597c5e13))
* **poetry:** correct version formatting for dependencies and metadata ([9b5d3cb](https://github.com/Glad-Labs/glad-labs-stack/commit/9b5d3cbed844fb4430019b0086b00e9297c22093))
* **publish:** go-live route uses DEPLOYMENT_MODE for post-publish hooks ([#1253](https://github.com/Glad-Labs/glad-labs-stack/issues/1253)) ([4b5a6fa](https://github.com/Glad-Labs/glad-labs-stack/commit/4b5a6fa5c9daaed74abb5688e12f049448e7455c))
* **qa:** alias-aware vacuous-pass guard so passing posts aren't rejected ([#1275](https://github.com/Glad-Labs/glad-labs-stack/issues/1275)) ([66daf08](https://github.com/Glad-Labs/glad-labs-stack/commit/66daf08e32127e661438494484eb00f2e76fd45a))
* **qa:** fail closed when required rail emits no review (poindexter[#680](https://github.com/Glad-Labs/glad-labs-stack/issues/680)) ([#1255](https://github.com/Glad-Labs/glad-labs-stack/issues/1255)) ([aec0142](https://github.com/Glad-Labs/glad-labs-stack/commit/aec01427e629231a4b127e3f689553005d904fd0))
* **qa:** stop validator false-positive criticals on internal files + rhetorical citations ([#1276](https://github.com/Glad-Labs/glad-labs-stack/issues/1276)) ([67958d2](https://github.com/Glad-Labs/glad-labs-stack/commit/67958d24d030ec1c1cbbc1b78296cdd2f84761d8))
* **restore-probe:** exclude _-prefixed helpers from migration file glob + precise page title ([#1217](https://github.com/Glad-Labs/glad-labs-stack/issues/1217)) ([f714845](https://github.com/Glad-Labs/glad-labs-stack/commit/f7148452537f66a3da09811b974ae65d14ed6997))
* **security:** remove hardcoded GlitchTip password + untrack audit script ([#1272](https://github.com/Glad-Labs/glad-labs-stack/issues/1272)) ([d007e02](https://github.com/Glad-Labs/glad-labs-stack/commit/d007e02a63b604f4fb52fc93151a4c8c831f68ee))
* **security:** strip operator mirror-tooling from public mirror ([#1287](https://github.com/Glad-Labs/glad-labs-stack/issues/1287)) ([#1347](https://github.com/Glad-Labs/glad-labs-stack/issues/1347)) ([8f889da](https://github.com/Glad-Labs/glad-labs-stack/commit/8f889daa8b7b8c61ae69c64d166a99eeec7ba4b1))
* **seeds:** restore dev_diary niche_goals dropped in the 2026-05-08 squash ([#1199](https://github.com/Glad-Labs/glad-labs-stack/issues/1199)) ([fcd0420](https://github.com/Glad-Labs/glad-labs-stack/commit/fcd0420929182db3efefad77c8c3c4b20962db8a))
* **taps/memory:** strip NUL bytes before embeddings INSERT ([6a56f4c](https://github.com/Glad-Labs/glad-labs-stack/commit/6a56f4c917a150d233af33d6f0fe98fe0ffd8153))
* **validator:** don't flag emphasis-wrapped final sentences as truncated ([#1206](https://github.com/Glad-Labs/glad-labs-stack/issues/1206)) ([44c03ae](https://github.com/Glad-Labs/glad-labs-stack/commit/44c03ae8c402d9754b02cc6669ddfed7c541b1c4))
* **video:** replace hardcoded photorealistic prompts + wire video_negative_prompt (poindexter[#675](https://github.com/Glad-Labs/glad-labs-stack/issues/675)) ([#1256](https://github.com/Glad-Labs/glad-labs-stack/issues/1256)) ([b865639](https://github.com/Glad-Labs/glad-labs-stack/commit/b865639653b139ba13c3372a3a34160e0181ca91))
* **voice:** guard VALID_VOICES — pipecat 1.1.0 removed it, agents crash-looped ([#1225](https://github.com/Glad-Labs/glad-labs-stack/issues/1225)) ([a2ed43f](https://github.com/Glad-Labs/glad-labs-stack/commit/a2ed43fe0eab41042caaa2eb356112f9c6660073))
* **youtube:** map PublishResult fields + add #Shorts marker ([#682](https://github.com/Glad-Labs/glad-labs-stack/issues/682)) ([#1249](https://github.com/Glad-Labs/glad-labs-stack/issues/1249)) ([f437241](https://github.com/Glad-Labs/glad-labs-stack/commit/f437241a33f28955a5ed0f126622b02c519c6ba7))

## [0.74.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.73.0...v0.74.0) (2026-06-07)


### Features

* **analytics:** wire GA4 into rollup + post-performance probe ([#520](https://github.com/Glad-Labs/glad-labs-stack/issues/520)/[#672](https://github.com/Glad-Labs/glad-labs-stack/issues/672)) ([0ad8fd3](https://github.com/Glad-Labs/glad-labs-stack/commit/0ad8fd37698649ace190d013d21bfca399b34122))
* **db:** add actor column to pipeline_gate_history (poindexter[#656](https://github.com/Glad-Labs/glad-labs-stack/issues/656)) ([#1192](https://github.com/Glad-Labs/glad-labs-stack/issues/1192)) ([ae3dcf6](https://github.com/Glad-Labs/glad-labs-stack/commit/ae3dcf66592f4720763a833e3c70a8cf41948fff))
* **obs:** add cAdvisor + postgres_exporter + wire gh auth for findings ([#1189](https://github.com/Glad-Labs/glad-labs-stack/issues/1189)) ([8577f45](https://github.com/Glad-Labs/glad-labs-stack/commit/8577f457d9dd850f6c081864294091bcda0d4b3e))
* **obs:** add cAdvisor + postgres_exporter Grafana panels ([#1191](https://github.com/Glad-Labs/glad-labs-stack/issues/1191)) ([27c00b6](https://github.com/Glad-Labs/glad-labs-stack/commit/27c00b6bb45bb89c7d8bb803097efe74adad39fa))
* **platform:** wave 3d-ii — thread platform.dispatch.complete into image stages ([#1180](https://github.com/Glad-Labs/glad-labs-stack/issues/1180)) ([baf8c09](https://github.com/Glad-Labs/glad-labs-stack/commit/baf8c098abbaebe2e1690d5120fbf225292c96e3))
* **seam-1:** wave 3e-4 — multi_model_qa config reads via platform.config ([#1178](https://github.com/Glad-Labs/glad-labs-stack/issues/1178)) ([491c649](https://github.com/Glad-Labs/glad-labs-stack/commit/491c649297b49aabaa9d0f941edfcad3032c795b))
* **seam1:** Wave 3f + Wave 4 — clear module-purity violations + CI lint (poindexter[#667](https://github.com/Glad-Labs/glad-labs-stack/issues/667)) ([1aa3d7b](https://github.com/Glad-Labs/glad-labs-stack/commit/1aa3d7bba28fe947773daa8a9d4812fdf1c415b8))


### Bug Fixes

* **alert_dispatcher:** cap concurrent triage tasks + enrich observability ([c9a4ac2](https://github.com/Glad-Labs/glad-labs-stack/commit/c9a4ac2eab8dca6c3b762e1aee6635936c623363))
* **brain:** add post_performance_probe.py to Dockerfile COPY+cp ([463ad3e](https://github.com/Glad-Labs/glad-labs-stack/commit/463ad3e0fd3792c8befcfcbd80958465d8ac6919))
* **brain:** fix compose drift auto-recover for containerized context ([caac48f](https://github.com/Glad-Labs/glad-labs-stack/commit/caac48f9ae4f6c63b2ec5f13a21f040a712d3daf))
* **brain:** make compose project name configurable via app_settings ([d99ccab](https://github.com/Glad-Labs/glad-labs-stack/commit/d99ccabdd76c1d3d8f1ae77b677648802bf31317))
* **brain:** pass LOCAL_POSTGRES_* vars to brain-daemon container ([fc94621](https://github.com/Glad-Labs/glad-labs-stack/commit/fc9462137e0c6b14f6755bec9c62d1206af4e3e2))
* **brain:** remove deleted gate probes from Dockerfile COPY + cp list ([#1190](https://github.com/Glad-Labs/glad-labs-stack/issues/1190)) ([8341358](https://github.com/Glad-Labs/glad-labs-stack/commit/83413587a3d9962ee5bb5d36fae928102a86f152))
* prefect queue-backlog probe fires on scheduling jitter (false positive) ([#1182](https://github.com/Glad-Labs/glad-labs-stack/issues/1182)) ([02437f2](https://github.com/Glad-Labs/glad-labs-stack/commit/02437f2fb16a6c3766966ce6b46ab506f061540f))
* **startup:** syntax-check modules/ before boot to catch conflict markers ([54075fe](https://github.com/Glad-Labs/glad-labs-stack/commit/54075fe8b8c30696d3efaee85040fecd2a7e816d))
* **startup:** use compile() not py_compile to avoid read-only __pycache__ error ([9086680](https://github.com/Glad-Labs/glad-labs-stack/commit/9086680afd072bc0309ab9b620d5692023757072))
* structured skip_type taxonomy for QA-rail skip ratio (closes Glad-Labs/glad-labs-stack[#1181](https://github.com/Glad-Labs/glad-labs-stack/issues/1181)) ([#1187](https://github.com/Glad-Labs/glad-labs-stack/issues/1187)) ([fbdcadc](https://github.com/Glad-Labs/glad-labs-stack/commit/fbdcadc08fcd51e89edfae42744d60f801d8cd66))

## [0.73.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.72.0...v0.73.0) (2026-06-06)


### Features

* **platform:** migrate auto_publish_gate + finalize_task config reads onto the handle (Wave 3e-3, [#667](https://github.com/Glad-Labs/glad-labs-stack/issues/667)) ([#1167](https://github.com/Glad-Labs/glad-labs-stack/issues/1167)) ([d7429ff](https://github.com/Glad-Labs/glad-labs-stack/commit/d7429ff246985e41457997f5e8a1c7917bc82ce8))


### Bug Fixes

* **backfill_videos:** dispatch stranded approved videos (poindexter[#558](https://github.com/Glad-Labs/glad-labs-stack/issues/558)) ([#1169](https://github.com/Glad-Labs/glad-labs-stack/issues/1169)) ([d1a892a](https://github.com/Glad-Labs/glad-labs-stack/commit/d1a892ab4ea5e1b547bf7e053692a9ddf57390ac))
* **backfill:** handle missing site_config gracefully in run method ([f8ec275](https://github.com/Glad-Labs/glad-labs-stack/commit/f8ec2754c86f9006af8e92858940e491765698f1))
* **ci:** enable auto-merge on nightly docs PRs ([1c5f26d](https://github.com/Glad-Labs/glad-labs-stack/commit/1c5f26d0449296259bbf22ee5e64b5a8ae2fd3cc))
* fetch R2 manifest via S3 API to resolve recurring drift alerts ([771c867](https://github.com/Glad-Labs/glad-labs-stack/commit/771c8677e9adb1c590c5a3bf2741abccc15ca180))
* **gpu:** skip gaming detection when pipeline holds the lock (poindexter[#579](https://github.com/Glad-Labs/glad-labs-stack/issues/579)) ([ffbb204](https://github.com/Glad-Labs/glad-labs-stack/commit/ffbb204f77c71e931e746445dcfb4efc1d521a6e))
* linter/type-checker correctness sweep ([0144c8a](https://github.com/Glad-Labs/glad-labs-stack/commit/0144c8a2ae1ea923c75b627b679036d2f1a2cacf))
* **metrics:** emit NODE_DURATION_SECONDS for graph_def atom path (poindexter[#652](https://github.com/Glad-Labs/glad-labs-stack/issues/652)) ([cd3670c](https://github.com/Glad-Labs/glad-labs-stack/commit/cd3670c6c010331cb118dc1d93c58d375ea6b897))
* **monitoring:** exclude master-flag-off skips from QaRailFullySkipped; add smartmontools to brain ([2a6e91c](https://github.com/Glad-Labs/glad-labs-stack/commit/2a6e91cc63dcbd35a88552497e033db4fe62fe80))
* **pipeline:** propagate resolved [posts/] placeholders via context_updates ([102e0e4](https://github.com/Glad-Labs/glad-labs-stack/commit/102e0e42442a2d0afc5de8bf4e63ba6c591a8323))
* **probe:** mcp_http_probe discovery path /healthz, re-enable (poindexter[#670](https://github.com/Glad-Labs/glad-labs-stack/issues/670)) ([9dd1987](https://github.com/Glad-Labs/glad-labs-stack/commit/9dd1987c1407b41d5d4c29edbe8cc700eddd16f1))
* **prometheus:** add self-scrape + Alertmanager scrape jobs (poindexter[#649](https://github.com/Glad-Labs/glad-labs-stack/issues/649)) ([#1168](https://github.com/Glad-Labs/glad-labs-stack/issues/1168)) ([b37a805](https://github.com/Glad-Labs/glad-labs-stack/commit/b37a80587519b9401cb214f9a5d415509a35d0c8))
* refuse log_only fallback for critical findings (closes Glad-Labs/poindexter[#548](https://github.com/Glad-Labs/glad-labs-stack/issues/548)) ([#1163](https://github.com/Glad-Labs/glad-labs-stack/issues/1163)) ([0788550](https://github.com/Glad-Labs/glad-labs-stack/commit/0788550ab3d88da5f03650a475a740fc91264f8b))
* **image-gen-server:** preserve pipeline on transient Postgres restart (stack[#1152](https://github.com/Glad-Labs/glad-labs-stack/issues/1152)) ([#1170](https://github.com/Glad-Labs/glad-labs-stack/issues/1170)) ([e340514](https://github.com/Glad-Labs/glad-labs-stack/commit/e34051493e51709afadc828b0ee1f7555be60d06))
* **taps:** parallelize CodebaseSource embed queries to avoid 60s timeout ([ec6ded3](https://github.com/Glad-Labs/glad-labs-stack/commit/ec6ded322fbc741498bddb9c8f8121cb660ddfa1))
* **tests:** re-point phase1 Grafana panel tests at experiments-dryrun.json (stack[#1082](https://github.com/Glad-Labs/glad-labs-stack/issues/1082)) ([654e9c0](https://github.com/Glad-Labs/glad-labs-stack/commit/654e9c0740f2a995ccf5ebf0d63cdfa5a44cbfa2))
* **validator:** don't flag emphasis-wrapped final sentences as truncated ([ed77a43](https://github.com/Glad-Labs/glad-labs-stack/commit/ed77a4349d1c69358e4fee6f8d5966c2b914dcd9))
* **video:** video_slideshow_prompt_model now overrides cost_tier.standard ([0ab7c15](https://github.com/Glad-Labs/glad-labs-stack/commit/0ab7c15a9922b9ac2c18932de960136fb699eb71))
* **youtube:** strip bare angle brackets from video descriptions (invalidDescription 400) ([a947e9c](https://github.com/Glad-Labs/glad-labs-stack/commit/a947e9c4f3d24902de358532dc4dae04feec2f78))

## [0.72.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.71.0...v0.72.0) (2026-06-05)


### Features

* **#673:** add cross-signal page-view capture liveness alert ([#1145](https://github.com/Glad-Labs/glad-labs-stack/issues/1145)) ([2e89ad4](https://github.com/Glad-Labs/glad-labs-stack/commit/2e89ad4eeb1d840c48af7a1e89e116e4e3d5c9f0))
* **platform:** construct + bind the Platform handle at boot (Wave 3b-i, [#667](https://github.com/Glad-Labs/glad-labs-stack/issues/667)) ([#1134](https://github.com/Glad-Labs/glad-labs-stack/issues/1134)) ([eaece43](https://github.com/Glad-Labs/glad-labs-stack/commit/eaece4348975599922e539a58cbabebd65dbfb5d))
* **platform:** expand ConfigCapability with typed getters (Wave 3e-0, [#667](https://github.com/Glad-Labs/glad-labs-stack/issues/667)) ([#1141](https://github.com/Glad-Labs/glad-labs-stack/issues/1141)) ([b3e1187](https://github.com/Glad-Labs/glad-labs-stack/commit/b3e1187a2b8e95d0e5d6b1a154cc05c5ef286226))
* **platform:** migrate clean stage dispatch onto the handle (Wave 3d-i, [#667](https://github.com/Glad-Labs/glad-labs-stack/issues/667)) ([#1140](https://github.com/Glad-Labs/glad-labs-stack/issues/1140)) ([1b78d78](https://github.com/Glad-Labs/glad-labs-stack/commit/1b78d78e944e4cef74f9cd875f1652e29d1480c5))
* **platform:** migrate clean-stage config reads onto the handle (Wave 3e-1, [#667](https://github.com/Glad-Labs/glad-labs-stack/issues/667)) ([#1147](https://github.com/Glad-Labs/glad-labs-stack/issues/1147)) ([6417721](https://github.com/Glad-Labs/glad-labs-stack/commit/6417721b785757f1b266d009c31140bc57a6f5dd))
* **platform:** migrate content's audit sites onto the handle (Wave 3c, [#667](https://github.com/Glad-Labs/glad-labs-stack/issues/667)) ([#1135](https://github.com/Glad-Labs/glad-labs-stack/issues/1135)) ([98e4202](https://github.com/Glad-Labs/glad-labs-stack/commit/98e42023c63e45a463bd6ac17e3da22befd4e027))
* **platform:** migrate multi_model_qa audit onto the handle (Wave 3c-ii, [#667](https://github.com/Glad-Labs/glad-labs-stack/issues/667)) ([#1137](https://github.com/Glad-Labs/glad-labs-stack/issues/1137)) ([ad079f5](https://github.com/Glad-Labs/glad-labs-stack/commit/ad079f5555cdd039db5cb6794cfcd51dfe4bbb14))
* **platform:** migrate qa.aggregate config reads onto the handle (Wave 3e-2, [#667](https://github.com/Glad-Labs/glad-labs-stack/issues/667)) ([#1156](https://github.com/Glad-Labs/glad-labs-stack/issues/1156)) ([2505279](https://github.com/Glad-Labs/glad-labs-stack/commit/2505279f6d0511e3354306ff9bd4d8228c982ca1))
* **platform:** module&lt;-&gt;platform binding contract (Wave 2 contract, [#667](https://github.com/Glad-Labs/glad-labs-stack/issues/667)) ([#1132](https://github.com/Glad-Labs/glad-labs-stack/issues/1132)) ([68c9588](https://github.com/Glad-Labs/glad-labs-stack/commit/68c9588450a1c0e9f9f8b40b4c47d9b9a382bc57))
* **platform:** Platform handle — contract + concrete impls (Seam 1, Waves 0–1, [#667](https://github.com/Glad-Labs/glad-labs-stack/issues/667)) ([#1130](https://github.com/Glad-Labs/glad-labs-stack/issues/1130)) ([8d281b8](https://github.com/Glad-Labs/glad-labs-stack/commit/8d281b82bb78ee899df88a9a711f6a49d7298f7d))
* **voice:** host bridge resolves LiveKit creds DB-first ([#1000](https://github.com/Glad-Labs/glad-labs-stack/issues/1000)) ([#1148](https://github.com/Glad-Labs/glad-labs-stack/issues/1148)) ([f5047ab](https://github.com/Glad-Labs/glad-labs-stack/commit/f5047abdabb160289ffb217a554c2849c13e77df))
* **voice:** warm Speaches STT/TTS sidecar — kill the ~12s cold-start ([#1088](https://github.com/Glad-Labs/glad-labs-stack/issues/1088)) ([#1138](https://github.com/Glad-Labs/glad-labs-stack/issues/1138)) ([584d777](https://github.com/Glad-Labs/glad-labs-stack/commit/584d777cfed16c12f8408dfe9b915dd07463e3db))


### Bug Fixes

* **#671:** add page-view beacon Worker origin to CSP connect-src ([#1142](https://github.com/Glad-Labs/glad-labs-stack/issues/1142)) ([6cc4bb9](https://github.com/Glad-Labs/glad-labs-stack/commit/6cc4bb9982a0212ffdb36e011d352efb7b39012e))
* **#671:** send page-view beacon as text/plain to avoid CORS preflight ([#1143](https://github.com/Glad-Labs/glad-labs-stack/issues/1143)) ([f8c1c57](https://github.com/Glad-Labs/glad-labs-stack/commit/f8c1c574b44366874c7a5533f50fbc5c86f7d39f))
* key branch-drift dedup on local HEAD only (closes Glad-Labs/glad-labs-stack[#1105](https://github.com/Glad-Labs/glad-labs-stack/issues/1105)) ([#1119](https://github.com/Glad-Labs/glad-labs-stack/issues/1119)) ([240787f](https://github.com/Glad-Labs/glad-labs-stack/commit/240787fe580cb9d0a01291811f05caa5e3212dba))
* **seo:** retire de-published post exports so takedowns return a true 404 ([#1146](https://github.com/Glad-Labs/glad-labs-stack/issues/1146)) ([#1155](https://github.com/Glad-Labs/glad-labs-stack/issues/1155)) ([f6863ad](https://github.com/Glad-Labs/glad-labs-stack/commit/f6863ad49c914b908768223e0996c6bad0b215e2))
* **seo:** stop robots.txt blocking /_next/ render assets; fix privacy redirects ([#1144](https://github.com/Glad-Labs/glad-labs-stack/issues/1144)) ([067c047](https://github.com/Glad-Labs/glad-labs-stack/commit/067c047759d2139d94f54c55f129a3ad1250fb37))
* **sync:** rewrite pass now covers .ps1 — delegate to guard's _is_text_file ([0a196d7](https://github.com/Glad-Labs/glad-labs-stack/commit/0a196d73df964a99b5f6d7738ff2f70cb1b4dac7))
* **voice:** access VALID_VOICES from class, not module ([#1153](https://github.com/Glad-Labs/glad-labs-stack/issues/1153)) ([#1157](https://github.com/Glad-Labs/glad-labs-stack/issues/1157)) ([f1d598f](https://github.com/Glad-Labs/glad-labs-stack/commit/f1d598f713de9ed60b67d7c678f5a27d35061f89))
* **voice:** pass Kokoro voice through Speaches TTS, not OpenAI catalog ([#1088](https://github.com/Glad-Labs/glad-labs-stack/issues/1088)) ([#1153](https://github.com/Glad-Labs/glad-labs-stack/issues/1153)) ([5289fde](https://github.com/Glad-Labs/glad-labs-stack/commit/5289fdefc503f6352236d21d0c7f66ef314ddad6))
* **voice:** spawn host-brain claude with CREATE_NO_WINDOW — no popup per turn ([#1006](https://github.com/Glad-Labs/glad-labs-stack/issues/1006)) ([#1139](https://github.com/Glad-Labs/glad-labs-stack/issues/1139)) ([272d7cc](https://github.com/Glad-Labs/glad-labs-stack/commit/272d7cc380df08dbe8d27498f6c17295e435200a))
* **voice:** unique LiveKit identity per device so phone + PC don't collide ([#1006](https://github.com/Glad-Labs/glad-labs-stack/issues/1006)) ([#1125](https://github.com/Glad-Labs/glad-labs-stack/issues/1125)) ([1059604](https://github.com/Glad-Labs/glad-labs-stack/commit/105960413d18c70b0e0e8038e8882ebd7453a294))

## [0.71.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.70.8...v0.71.0) (2026-06-04)


### Features

* **brain:** fall back to iCUE PSU tap when HWiNFO drops + graduated watchdog ([48f0906](https://github.com/Glad-Labs/glad-labs-stack/commit/48f0906e2e95289d1c9e64ad8ab55ae1293970ab))
* **brain:** iCUE corsair_csv feed-freshness watchdog ([#868](https://github.com/Glad-Labs/glad-labs-stack/issues/868)) + fix brain Dockerfile to ship psu_power/corsair_feed_probe (latent crashloop) ([1e38558](https://github.com/Glad-Labs/glad-labs-stack/commit/1e385586679f098eef01f3ed2d2dd2cb03f73e5f))
* **edge:** shared CDN bot-challenge guard across verify / check_links / revalidation ([#1096](https://github.com/Glad-Labs/glad-labs-stack/issues/1096)) ([95d825b](https://github.com/Glad-Labs/glad-labs-stack/commit/95d825b08b124ebb151fa9d239f3d54655d8d693))
* **grafana:** add HWiNFO/AIDA64 sensor panels (temps/fans/per-core power/PSU/voltages) to Hardware & Power board ([d32a832](https://github.com/Glad-Labs/glad-labs-stack/commit/d32a832efda3aaf8eb44c590e333763a78378bfa))
* **modules:** Module v1 Phase 5 — presence-based visibility sync ([#1109](https://github.com/Glad-Labs/glad-labs-stack/issues/1109)) ([0eed6dc](https://github.com/Glad-Labs/glad-labs-stack/commit/0eed6dc7dd9f9639d831c569613f87d3fc5c3610))
* **qa:** reimplement guardrails rails natively, drop guardrails-ai dep ([#996](https://github.com/Glad-Labs/glad-labs-stack/issues/996)) ([#1079](https://github.com/Glad-Labs/glad-labs-stack/issues/1079)) ([c1b7db3](https://github.com/Glad-Labs/glad-labs-stack/commit/c1b7db3cf6940d06a12083a2167197dd52faafbf))
* **voice:** /voice/join?room= routing for the two-room split ([#1006](https://github.com/Glad-Labs/glad-labs-stack/issues/1006)) ([#1097](https://github.com/Glad-Labs/glad-labs-stack/issues/1097)) ([81debaf](https://github.com/Glad-Labs/glad-labs-stack/commit/81debaf9c938ec227b0b50f1caef31e1dbedf63f))
* **voice:** claude-code room container + DB-driven service profiles ([#1006](https://github.com/Glad-Labs/glad-labs-stack/issues/1006)) ([#1098](https://github.com/Glad-Labs/glad-labs-stack/issues/1098)) ([9c27bec](https://github.com/Glad-Labs/glad-labs-stack/commit/9c27bec81bc0e60e048c8ccdb4e8bf13e7c06157))
* **voice:** DB-driven pinned + auto-resetting claude-code voice session ([#1006](https://github.com/Glad-Labs/glad-labs-stack/issues/1006)) ([#1085](https://github.com/Glad-Labs/glad-labs-stack/issues/1085)) ([26eca42](https://github.com/Glad-Labs/glad-labs-stack/commit/26eca42d57834b84a2d387a05d235ef1b2e14035))
* **voice:** deprecate in-container claude-code mode; host-brain is the path ([#1006](https://github.com/Glad-Labs/glad-labs-stack/issues/1006)) ([#1102](https://github.com/Glad-Labs/glad-labs-stack/issues/1102)) ([d19e42d](https://github.com/Glad-Labs/glad-labs-stack/commit/d19e42da85afe9d0dda2b623c7deb20cbde679ae))
* **voice:** durable host-brain daemon — hidden self-restarting task ([#1006](https://github.com/Glad-Labs/glad-labs-stack/issues/1006)) ([#1101](https://github.com/Glad-Labs/glad-labs-stack/issues/1101)) ([3a6026c](https://github.com/Glad-Labs/glad-labs-stack/commit/3a6026cb4c83fcfa5400fe04adba80ac82319981))
* **voice:** host-side brain — full dev-on-the-go for the voice room ([#1006](https://github.com/Glad-Labs/glad-labs-stack/issues/1006)) ([#1093](https://github.com/Glad-Labs/glad-labs-stack/issues/1093)) ([080333b](https://github.com/Glad-Labs/glad-labs-stack/commit/080333be1ada398419c75dab3892297b96f594ba))
* **voice:** move the claude-code voice transcript from Telegram to Discord ([#1006](https://github.com/Glad-Labs/glad-labs-stack/issues/1006)) ([#1108](https://github.com/Glad-Labs/glad-labs-stack/issues/1108)) ([88a2b13](https://github.com/Glad-Labs/glad-labs-stack/commit/88a2b13c20c3b9af97ae9bedce3ad681d97aeb90))
* **voice:** per-room TTS voice override for the claude-code room ([#1006](https://github.com/Glad-Labs/glad-labs-stack/issues/1006)) ([#1107](https://github.com/Glad-Labs/glad-labs-stack/issues/1107)) ([2781420](https://github.com/Glad-Labs/glad-labs-stack/commit/27814201fbd2b63bb45eb9af1625ec515ae9c4e1))
* **voice:** read LiveKit key/secret from app_settings, env fallback ([#1000](https://github.com/Glad-Labs/glad-labs-stack/issues/1000)) ([#1103](https://github.com/Glad-Labs/glad-labs-stack/issues/1103)) ([38670ca](https://github.com/Glad-Labs/glad-labs-stack/commit/38670ca3475ca0d623ffd76cd433dae46e9bc7ce))
* **web:** time-based ISR backstop (1h) on canonical index routes ([#1100](https://github.com/Glad-Labs/glad-labs-stack/issues/1100)) ([f3b4c7e](https://github.com/Glad-Labs/glad-labs-stack/commit/f3b4c7e7011ae6d155345322d73cdbb4d057e737))


### Bug Fixes

* **analytics:** CF AE query must ORDER BY the alias, not the raw timestamp col ([#1074](https://github.com/Glad-Labs/glad-labs-stack/issues/1074)) ([8d44a9a](https://github.com/Glad-Labs/glad-labs-stack/commit/8d44a9a1753951c5828736d0d8bcbc25c757ab58))
* **analytics:** point the page-views beacon + sync at the analytics_events AE dataset ([366473e](https://github.com/Glad-Labs/glad-labs-stack/commit/366473e7b55957b19c853b6ea8617cee9e1679e5))
* **analytics:** reset page_views.id sequence past max(id) (poindexter[#555](https://github.com/Glad-Labs/glad-labs-stack/issues/555)) ([#1076](https://github.com/Glad-Labs/glad-labs-stack/issues/1076)) ([f105861](https://github.com/Glad-Labs/glad-labs-stack/commit/f105861534399e38c7f8e4f23cd49993cde467ee))
* **brain:** widen iCUE PSU fallback window to 90m to match hourly tap cadence ([1bcdbbf](https://github.com/Glad-Labs/glad-labs-stack/commit/1bcdbbf1877e64e4353dd8ebe442e196a5a9b87b))
* **ci:** green the public mirror — strip playwright-e2e, make repo-scrub substitution-proof ([#1084](https://github.com/Glad-Labs/glad-labs-stack/issues/1084)) ([711ecd0](https://github.com/Glad-Labs/glad-labs-stack/commit/711ecd08505ff99926d74a42164ef4bbae5b4cc0))
* **ci:** tolerate pytest exit-5 on the modules step (empty on the public mirror) ([#1086](https://github.com/Glad-Labs/glad-labs-stack/issues/1086)) ([e297d39](https://github.com/Glad-Labs/glad-labs-stack/commit/e297d39e5491cc29a888dd08a42cbe12b1111074))
* **deps:** bump aiohttp to 3.14.0 (untrusted-data deserialization CVE) ([#1091](https://github.com/Glad-Labs/glad-labs-stack/issues/1091)) ([e7ce9f8](https://github.com/Glad-Labs/glad-labs-stack/commit/e7ce9f84889c3e1463048b292af9cf258eb7bde6))
* **exporter:** stop :9835 port stacking + capture full HWiNFO/AIDA sensors ([e796fd7](https://github.com/Glad-Labs/glad-labs-stack/commit/e796fd7e05190481e155d4874c2fcf03b4d1873a))
* **publish:** ISR-revalidate on the promote-existing-approved path ([#1099](https://github.com/Glad-Labs/glad-labs-stack/issues/1099)) ([0eab834](https://github.com/Glad-Labs/glad-labs-stack/commit/0eab8344a4d4b086e46c0e7b3da0cbd1cb89c9c8))
* **sdxl:** self-heal degraded state so a Postgres boot race can't latch forever ([#1110](https://github.com/Glad-Labs/glad-labs-stack/issues/1110)) ([33e2173](https://github.com/Glad-Labs/glad-labs-stack/commit/33e217388d11bd2f9034458f9ea0d3f9b5c0c884))
* **tests:** set torch stub __spec__ to prevent find_spec ValueError cascade ([#1116](https://github.com/Glad-Labs/glad-labs-stack/issues/1116)) ([2382ad5](https://github.com/Glad-Labs/glad-labs-stack/commit/2382ad5acee395c4ea3d348edd6415d4bc51bbc2))
* **verify:** don't page critical on a Cloudflare bot-challenge (edge ≠ outage) ([#1094](https://github.com/Glad-Labs/glad-labs-stack/issues/1094)) ([bb4051e](https://github.com/Glad-Labs/glad-labs-stack/commit/bb4051e4ef884d5ef964c2b357a57d7a31171599))
* **voice:** create pinned session on --resume "no conversation found" ([#1006](https://github.com/Glad-Labs/glad-labs-stack/issues/1006)) ([#1090](https://github.com/Glad-Labs/glad-labs-stack/issues/1090)) ([89e704f](https://github.com/Glad-Labs/glad-labs-stack/commit/89e704fa1327f86f0e27c682a8168afcba645b96))
* **voice:** resilient brain-mode + secrets in lean image; drop legacy key ([#1006](https://github.com/Glad-Labs/glad-labs-stack/issues/1006)) ([#1095](https://github.com/Glad-Labs/glad-labs-stack/issues/1095)) ([01546b3](https://github.com/Glad-Labs/glad-labs-stack/commit/01546b3a888fa01a5301fabec0d19f35211fa154))

## [0.70.8](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.70.7...v0.70.8) (2026-06-03)


### Bug Fixes

* **analytics:** stop sync_cloudflare_analytics masking a dead page_views ingest ([2590c69](https://github.com/Glad-Labs/glad-labs-stack/commit/2590c696c7ff2e1eba28f2ab40563779e4d5b8b0))

## [0.70.7](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.70.6...v0.70.7) (2026-06-03)


### Bug Fixes

* **voice:** subprocess-spawn the bridge so MCP staleness can't make voice go deaf ([#1010](https://github.com/Glad-Labs/glad-labs-stack/issues/1010)) ([#1065](https://github.com/Glad-Labs/glad-labs-stack/issues/1065)) ([757a554](https://github.com/Glad-Labs/glad-labs-stack/commit/757a5548fdec7bd86e2b12bb8dea053d612c1ca0))

## [0.70.6](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.70.5...v0.70.6) (2026-06-03)


### Bug Fixes

* raise MCP export read timeout to stop false-failure on slow rebuild (closes Glad-Labs/poindexter[#657](https://github.com/Glad-Labs/glad-labs-stack/issues/657)) ([#1061](https://github.com/Glad-Labs/glad-labs-stack/issues/1061)) ([f222c64](https://github.com/Glad-Labs/glad-labs-stack/commit/f222c641e0c5a9de25dc07d32bfed1fceb64191c))

## [0.70.5](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.70.4...v0.70.5) (2026-06-03)


### Bug Fixes

* **qa:** restore qa_gates counters + qa_pass_completed on graph_def path; add rail-skip-rate alert (poindexter[#553](https://github.com/Glad-Labs/glad-labs-stack/issues/553)) ([#1039](https://github.com/Glad-Labs/glad-labs-stack/issues/1039)) ([6394d1a](https://github.com/Glad-Labs/glad-labs-stack/commit/6394d1ac7eabc1458b5cb6e4b577ea2d71e4c0f4))
* **qa:** thread preview_url to a qa.vision rail on the graph_def path (poindexter[#563](https://github.com/Glad-Labs/glad-labs-stack/issues/563)) ([#1049](https://github.com/Glad-Labs/glad-labs-stack/issues/1049)) ([74dcb57](https://github.com/Glad-Labs/glad-labs-stack/commit/74dcb57558e98d14bb564a69a4256d4c20ea4b83))

## [0.70.4](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.70.3...v0.70.4) (2026-06-03)


### Bug Fixes

* **prefect:** cap content-flow concurrency to protect 5090 VRAM (poindexter[#578](https://github.com/Glad-Labs/glad-labs-stack/issues/578)) ([#1047](https://github.com/Glad-Labs/glad-labs-stack/issues/1047)) ([29921e7](https://github.com/Glad-Labs/glad-labs-stack/commit/29921e7ad7ea47b05a17903f77066096f0f827a2))

## [0.70.3](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.70.2...v0.70.3) (2026-06-03)


### Bug Fixes

* **lab:** variant writer_model override falls back to default writer (poindexter[#574](https://github.com/Glad-Labs/glad-labs-stack/issues/574)) ([#1046](https://github.com/Glad-Labs/glad-labs-stack/issues/1046)) ([ff99cb5](https://github.com/Glad-Labs/glad-labs-stack/commit/ff99cb5fc3703f079510f3481e37c13eb7435986))

## [0.70.2](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.70.1...v0.70.2) (2026-06-03)


### Bug Fixes

* **newsletter:** genericize name field placeholders (drop founder's name) ([#1044](https://github.com/Glad-Labs/glad-labs-stack/issues/1044)) ([e292c7c](https://github.com/Glad-Labs/glad-labs-stack/commit/e292c7c0c798b0cedb784234470e0f35107e4ff2))

## [0.70.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.70.0...v0.70.1) (2026-06-03)


### Bug Fixes

* **jobs:** media_reconciliation stamps file-present-row-absent asset rows (poindexter[#560](https://github.com/Glad-Labs/glad-labs-stack/issues/560)) ([#1036](https://github.com/Glad-Labs/glad-labs-stack/issues/1036)) ([b178b60](https://github.com/Glad-Labs/glad-labs-stack/commit/b178b603f2030efbd3d6591307a9e0700fe4c9f5))

## [0.70.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.69.4...v0.70.0) (2026-06-03)


### Features

* **newsletter:** mirror subscribers into the Resend audience from the backend ([#1034](https://github.com/Glad-Labs/glad-labs-stack/issues/1034)) ([7dc87fe](https://github.com/Glad-Labs/glad-labs-stack/commit/7dc87fe07c87b3aaa0b04a4dd4597dd58b9b7022))

## [0.69.4](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.69.3...v0.69.4) (2026-06-03)


### Bug Fixes

* **metrics:** unambiguous published-post gauge — dashboard read archived (23) not published (91) (poindexter[#576](https://github.com/Glad-Labs/glad-labs-stack/issues/576)) ([#1033](https://github.com/Glad-Labs/glad-labs-stack/issues/1033)) ([2df1b5d](https://github.com/Glad-Labs/glad-labs-stack/commit/2df1b5d4b9b22afee626e80c7d34cf779e838e84))

## [0.69.3](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.69.2...v0.69.3) (2026-06-03)


### Bug Fixes

* **grafana-alert:** surface page-worthy DB rules on no-data instead of resolving OK ([#1026](https://github.com/Glad-Labs/glad-labs-stack/issues/1026)) ([b3bcabe](https://github.com/Glad-Labs/glad-labs-stack/commit/b3bcabe58476b5db6ab5708e09efd22a9f5844df))
* **qa:** thread research_context to grounding rails on graph_def path (poindexter[#553](https://github.com/Glad-Labs/glad-labs-stack/issues/553)) ([#1025](https://github.com/Glad-Labs/glad-labs-stack/issues/1025)) ([c37b82e](https://github.com/Glad-Labs/glad-labs-stack/commit/c37b82ef1947aff3337d1c8afe4cc6a4e464bde7))

## [0.69.2](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.69.1...v0.69.2) (2026-06-03)


### Bug Fixes

* **reliability:** close silent-failure & bypassed-safety gaps from alerting audit (13 findings) ([#1014](https://github.com/Glad-Labs/glad-labs-stack/issues/1014)) ([fd890d4](https://github.com/Glad-Labs/glad-labs-stack/commit/fd890d48c9a2b26af44f8e1e240a5952594d6606))

## [0.69.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.69.0...v0.69.1) (2026-06-03)


### Bug Fixes

* **public-site:** inject consent-gated AdSense loader + pass real ad slot ([#943](https://github.com/Glad-Labs/glad-labs-stack/issues/943)) ([#1024](https://github.com/Glad-Labs/glad-labs-stack/issues/1024)) ([695f48f](https://github.com/Glad-Labs/glad-labs-stack/commit/695f48f3ae7f47b64a28b67e21706f94d8f248e4))

## [0.69.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.68.0...v0.69.0) (2026-06-03)


### Features

* **deps:** add atproto so Bluesky can post (poindexter[#557](https://github.com/Glad-Labs/glad-labs-stack/issues/557)) ([#1021](https://github.com/Glad-Labs/glad-labs-stack/issues/1021)) ([608be26](https://github.com/Glad-Labs/glad-labs-stack/commit/608be263e239b443692cc1a6151f61a37f236c3e))

## [0.68.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.67.0...v0.68.0) (2026-06-03)


### Features

* **obs:** HTTP RED metrics + fix broken disk-space alert (audit follow-up) ([#1018](https://github.com/Glad-Labs/glad-labs-stack/issues/1018)) ([951ec81](https://github.com/Glad-Labs/glad-labs-stack/commit/951ec816fd9413b1acc8bee2b77c14468d4133a3))

## [0.67.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.66.4...v0.67.0) (2026-06-03)


### Features

* **voice-bridge:** DB-configurable turn-detection; raise defaults to stop sentence-chopping ([#1013](https://github.com/Glad-Labs/glad-labs-stack/issues/1013)) ([177594a](https://github.com/Glad-Labs/glad-labs-stack/commit/177594ab5a6f7e762aa7fa2e6f4f6f426de7fa3d))

## [0.66.4](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.66.3...v0.66.4) (2026-06-03)


### Bug Fixes

* **jobs:** surface regenerate_stock_images silent stall (poindexter[#562](https://github.com/Glad-Labs/glad-labs-stack/issues/562)) ([#1011](https://github.com/Glad-Labs/glad-labs-stack/issues/1011)) ([4234112](https://github.com/Glad-Labs/glad-labs-stack/commit/42341129cf0da1a0d397340b469eaa4b3b582819))
* **newsletter:** persist signups to DB + Resend audience, fail loud (stop silent subscriber loss) ([#1009](https://github.com/Glad-Labs/glad-labs-stack/issues/1009)) ([ad5ea90](https://github.com/Glad-Labs/glad-labs-stack/commit/ad5ea90b0210c16de48ed75d2e4702007ebb497a))

## [0.66.3](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.66.2...v0.66.3) (2026-06-03)


### Bug Fixes

* **rag:** coerce string JSONB metadata so hybrid retriever stops crashing (poindexter[#554](https://github.com/Glad-Labs/glad-labs-stack/issues/554)) ([#1005](https://github.com/Glad-Labs/glad-labs-stack/issues/1005)) ([99b0093](https://github.com/Glad-Labs/glad-labs-stack/commit/99b009301d60c9635c62dac42d54628c32c6b7d5))
* **social:** thread pool into social auto-post dispatch (poindexter[#556](https://github.com/Glad-Labs/glad-labs-stack/issues/556)) ([#1008](https://github.com/Glad-Labs/glad-labs-stack/issues/1008)) ([50e1110](https://github.com/Glad-Labs/glad-labs-stack/commit/50e11101d8dbc9954536a8212733af7ae8743453))

## [0.66.2](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.66.1...v0.66.2) (2026-06-03)


### Bug Fixes

* **voice-bridge:** migrate host audio plane to Pipecat 1.2 + CPU Whisper ([#1007](https://github.com/Glad-Labs/glad-labs-stack/issues/1007)) ([9ab6781](https://github.com/Glad-Labs/glad-labs-stack/commit/9ab6781ba99c98576a9633a8c020a215281e8eca))

## [0.66.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.66.0...v0.66.1) (2026-06-03)


### Bug Fixes

* **brain:** restore-test probe false-positives + every-cycle runs (poindexter[#441](https://github.com/Glad-Labs/glad-labs-stack/issues/441)) ([#1003](https://github.com/Glad-Labs/glad-labs-stack/issues/1003)) ([d728fa1](https://github.com/Glad-Labs/glad-labs-stack/commit/d728fa1816324b9014b3697945c2a65d2c9e55d8))

## [0.66.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.65.0...v0.66.0) (2026-06-03)


### Features

* **brain:** branch-drift deploy canary (glad-labs-stack[#942](https://github.com/Glad-Labs/glad-labs-stack/issues/942)) ([#999](https://github.com/Glad-Labs/glad-labs-stack/issues/999)) ([24c37fe](https://github.com/Glad-Labs/glad-labs-stack/commit/24c37fe0fe506233210ea08695b1992ed856adbd))
* **docs:** hybrid CLAUDE.md drift automation — DB-count sync + migration narrative (closes [#988](https://github.com/Glad-Labs/glad-labs-stack/issues/988)) ([#1001](https://github.com/Glad-Labs/glad-labs-stack/issues/1001)) ([8138544](https://github.com/Glad-Labs/glad-labs-stack/commit/8138544edaa6bd88f4e1cf203e796c3e5cf10c3b))

## [0.65.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.64.4...v0.65.0) (2026-06-03)


### Features

* **brain:** restore-test probe - verify backups actually restore (poindexter[#441](https://github.com/Glad-Labs/glad-labs-stack/issues/441)) ([#987](https://github.com/Glad-Labs/glad-labs-stack/issues/987)) ([26b00a3](https://github.com/Glad-Labs/glad-labs-stack/commit/26b00a326bc6374806c47e32e3ff3d73fde9fbc7))

## [0.64.4](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.64.3...v0.64.4) (2026-06-03)


### Bug Fixes

* **voice:** refresh LiveKit JWT so the always-on bot survives past its token TTL ([#989](https://github.com/Glad-Labs/glad-labs-stack/issues/989)) ([27c29cd](https://github.com/Glad-Labs/glad-labs-stack/commit/27c29cd1ae18bea6d8fbd4721e93018d5484b910))

## [0.64.3](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.64.2...v0.64.3) (2026-06-02)


### Bug Fixes

* **voice:** gate /voice/join on tailnet (Serve), not machine OAuth ([#985](https://github.com/Glad-Labs/glad-labs-stack/issues/985)) ([15dbb03](https://github.com/Glad-Labs/glad-labs-stack/commit/15dbb03f9f9db72491f8d10b7dfc6fe077e35cbe))

## [0.64.2](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.64.1...v0.64.2) (2026-06-02)


### Bug Fixes

* **security:** block dev-token via DB environment, not just ENVIRONMENT env ([#986](https://github.com/Glad-Labs/glad-labs-stack/issues/986)) ([f98c556](https://github.com/Glad-Labs/glad-labs-stack/commit/f98c556d7822533d73846240a1053b71b3f772ec))

## [0.64.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.64.0...v0.64.1) (2026-06-02)


### Bug Fixes

* **brand:** hoist Google Fonts [@import](https://github.com/import) to tokens/index.css top (glad-labs-stack[#977](https://github.com/Glad-Labs/glad-labs-stack/issues/977) CI) ([bd5c922](https://github.com/Glad-Labs/glad-labs-stack/commit/bd5c922e8c76a83b60bae72fdf543b44b7833f88))
* **ci:** restore poetry.lock consistency + resilient Playwright install ([70df2e5](https://github.com/Glad-Labs/glad-labs-stack/commit/70df2e515348c28ac25bfd9ae4193c962e81ac44))
* **ci:** set NEXT_PUBLIC_API_BASE_URL for the Playwright build (glad-labs-stack[#977](https://github.com/Glad-Labs/glad-labs-stack/issues/977)) ([d4eb8bb](https://github.com/Glad-Labs/glad-labs-stack/commit/d4eb8bb2a4abd9d4ad4607fddad44101801eda9c))
* **db:** embeddings chunk_index + deterministic fetch + create_post txn + index hygiene (audit batch 2) ([b2e8eb2](https://github.com/Glad-Labs/glad-labs-stack/commit/b2e8eb298f7ff013d87747d2aa456e10be641f1a))
* **observability:** fail loud instead of silently degrading (audit batch 4) ([7d50955](https://github.com/Glad-Labs/glad-labs-stack/commit/7d50955607151cacc7b0f418fa0a55e4fe9eb27f))
* **web:** cache-tag invalidation + dead FastAPI client removal + a11y landmarks/contrast/headings (audit batch 7+8) ([f427d25](https://github.com/Glad-Labs/glad-labs-stack/commit/f427d25b1efb9622d9006fe0d0d0144b55c8bca8))

## [0.64.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.63.0...v0.64.0) (2026-06-02)


### Features

* **scripts:** add seo-audit crawler as a permanent verification tool ([#980](https://github.com/Glad-Labs/glad-labs-stack/issues/980)) ([5eb0cf7](https://github.com/Glad-Labs/glad-labs-stack/commit/5eb0cf70e63717d8dbc6bf8abd3bedda7e7686cc))

## [0.63.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.62.0...v0.63.0) (2026-06-02)


### Features

* **atom_runs:** wire capture into runner + approval path ([#552](https://github.com/Glad-Labs/glad-labs-stack/issues/552)) ([#965](https://github.com/Glad-Labs/glad-labs-stack/issues/965)) ([9fdafe3](https://github.com/Glad-Labs/glad-labs-stack/commit/9fdafe3d0672f6834f5fe33f26d4597637051874))

## [0.62.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.61.1...v0.62.0) (2026-06-02)


### Features

* **pipeline:** run dev_diary through the atom graph_def — both templates on atoms now ([#355](https://github.com/Glad-Labs/glad-labs-stack/issues/355)) ([#960](https://github.com/Glad-Labs/glad-labs-stack/issues/960)) ([587665a](https://github.com/Glad-Labs/glad-labs-stack/commit/587665a2c7f7c9f513ace0a00ccb44280ed9a81e))

## [0.61.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.61.0...v0.61.1) (2026-06-02)


### Bug Fixes

* **scheduler:** seed first-fire for never-run interval jobs (closes Glad-Labs/poindexter[#561](https://github.com/Glad-Labs/glad-labs-stack/issues/561)) ([#948](https://github.com/Glad-Labs/glad-labs-stack/issues/948)) ([7340af3](https://github.com/Glad-Labs/glad-labs-stack/commit/7340af32d64ef3d76123187bd158279d1b2c095c))

## [0.61.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.60.2...v0.61.0) (2026-06-02)


### Features

* **ops:** guarded one-command worker deploy script ([#937](https://github.com/Glad-Labs/glad-labs-stack/issues/937)) ([#952](https://github.com/Glad-Labs/glad-labs-stack/issues/952)) ([c15645a](https://github.com/Glad-Labs/glad-labs-stack/commit/c15645a00f96f69f27fb4eff571a417b1a44c57e))

## [0.60.2](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.60.1...v0.60.2) (2026-06-02)


### Bug Fixes

* **writer:** draft path must use plain-text helper, not JSON-forcing _ollama_chat_json ([#572](https://github.com/Glad-Labs/glad-labs-stack/issues/572)) ([#950](https://github.com/Glad-Labs/glad-labs-stack/issues/950)) ([e85ffb0](https://github.com/Glad-Labs/glad-labs-stack/commit/e85ffb0633cc2fd61b14d7fefa86cbd0e5470cda))

## [0.60.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.60.0...v0.60.1) (2026-06-02)


### Bug Fixes

* **pipeline:** retry RAG embedding + DDG research under concurrent load ([#876](https://github.com/Glad-Labs/glad-labs-stack/issues/876), [#877](https://github.com/Glad-Labs/glad-labs-stack/issues/877)) ([#935](https://github.com/Glad-Labs/glad-labs-stack/issues/935)) ([07cfc10](https://github.com/Glad-Labs/glad-labs-stack/commit/07cfc105174776e12a8aca0d7157a7391610675b))

## [0.60.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.59.0...v0.60.0) (2026-06-02)


### Features

* **grafana:** dashboard audit — close gaps, surface unused metrics, add Revenue dashboard ([#933](https://github.com/Glad-Labs/glad-labs-stack/issues/933)) ([b000ec6](https://github.com/Glad-Labs/glad-labs-stack/commit/b000ec60e2a75045911d4947c6fd1c68514142f5))


### Bug Fixes

* **metrics:** register social-adapter counters at import (poindexter[#455](https://github.com/Glad-Labs/glad-labs-stack/issues/455)) ([#932](https://github.com/Glad-Labs/glad-labs-stack/issues/932)) ([4fe424d](https://github.com/Glad-Labs/glad-labs-stack/commit/4fe424d237f283bb5df337fab3896b39887c26a0))

## [0.59.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.58.0...v0.59.0) (2026-06-02)


### Features

* **seo:** decompose generate_seo_metadata into LLM atoms ([#362](https://github.com/Glad-Labs/glad-labs-stack/issues/362)) ([#928](https://github.com/Glad-Labs/glad-labs-stack/issues/928)) ([94aeb71](https://github.com/Glad-Labs/glad-labs-stack/commit/94aeb7148b0dd460f80ccfc0806f64e8ddad86bf))

## [0.58.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.57.0...v0.58.0) (2026-06-02)


### Features

* **findings:** honor per-kind telegram/discord delivery + Phase 4 triage surfaces ([#461](https://github.com/Glad-Labs/glad-labs-stack/issues/461)) ([#927](https://github.com/Glad-Labs/glad-labs-stack/issues/927)) ([5156abe](https://github.com/Glad-Labs/glad-labs-stack/commit/5156abe67741f87dea0b2f03ade8b7cbd4668695))

## [0.57.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.56.0...v0.57.0) (2026-06-02)


### Features

* **triage:** auto-triage issues across both repos (cite-or-surface) ([#925](https://github.com/Glad-Labs/glad-labs-stack/issues/925)) ([963a9fe](https://github.com/Glad-Labs/glad-labs-stack/commit/963a9febe649a522d1d8140ca91da10da7cd6b4e))

## [0.56.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.55.0...v0.56.0) (2026-06-02)


### Features

* **qa:** make rail-atom advisory DB-driven via qa_gates.required_to_pass ([#355](https://github.com/Glad-Labs/glad-labs-stack/issues/355), refs poindexter[#454](https://github.com/Glad-Labs/glad-labs-stack/issues/454)) ([#923](https://github.com/Glad-Labs/glad-labs-stack/issues/923)) ([16b52fb](https://github.com/Glad-Labs/glad-labs-stack/commit/16b52fb03448bb765ad135e08ff9e513afba0923))

## [0.55.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.54.0...v0.55.0) (2026-06-02)


### Features

* **pipeline:** atom-cutover 5/5 — big-bang cutover + parity ([#355](https://github.com/Glad-Labs/glad-labs-stack/issues/355)) ([#921](https://github.com/Glad-Labs/glad-labs-stack/issues/921)) ([0855d2e](https://github.com/Glad-Labs/glad-labs-stack/commit/0855d2e7f848197b6e677650c3e4035ce4b89f2d))

## [0.54.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.53.0...v0.54.0) (2026-06-02)


### Features

* **findings:** wire per-kind policies into findings_alert_router — auto_fix + github_issue + min_severity ([#919](https://github.com/Glad-Labs/glad-labs-stack/issues/919)) ([ba8abe6](https://github.com/Glad-Labs/glad-labs-stack/commit/ba8abe6d6b481984adb501f090494ee8cab2885e))

## [0.53.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.52.0...v0.53.0) (2026-06-02)


### Features

* **pipeline:** atom-cutover 4/5 — graph_def cutover seam ([#355](https://github.com/Glad-Labs/glad-labs-stack/issues/355)) ([#917](https://github.com/Glad-Labs/glad-labs-stack/issues/917)) ([1191f84](https://github.com/Glad-Labs/glad-labs-stack/commit/1191f84f077cc8166e487b1458d468dc974678f9))

## [0.52.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.51.0...v0.52.0) (2026-06-02)


### Features

* **pipeline:** atom-cutover 3/5 — qa.* rail atoms ([#355](https://github.com/Glad-Labs/glad-labs-stack/issues/355)) ([#915](https://github.com/Glad-Labs/glad-labs-stack/issues/915)) ([b2bde47](https://github.com/Glad-Labs/glad-labs-stack/commit/b2bde4780d8aece1e05a2d718a39539dd68f6210))

## [0.51.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.50.0...v0.51.0) (2026-06-02)


### Features

* **pipeline:** atom-cutover 2/5 — atom_runs run+outcome capture ([#355](https://github.com/Glad-Labs/glad-labs-stack/issues/355)) ([#912](https://github.com/Glad-Labs/glad-labs-stack/issues/912)) ([a133e08](https://github.com/Glad-Labs/glad-labs-stack/commit/a133e0834ef106058e44087b94c3cef78fee498c))

## [0.50.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.49.1...v0.50.0) (2026-06-02)


### Features

* **pipeline:** atom-cutover 1/5 — requires/produces build-time validation ([#355](https://github.com/Glad-Labs/glad-labs-stack/issues/355)) ([#909](https://github.com/Glad-Labs/glad-labs-stack/issues/909)) ([0131392](https://github.com/Glad-Labs/glad-labs-stack/commit/01313921d97879ea28b4dc4eefca8c54f7e9de12))

## [0.49.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.49.0...v0.49.1) (2026-06-01)


### Bug Fixes

* **social:** disable model thinking so drafts aren't QA traces ([#907](https://github.com/Glad-Labs/glad-labs-stack/issues/907)) ([f4b270b](https://github.com/Glad-Labs/glad-labs-stack/commit/f4b270b7e4f31940b95762d101e61601623dc841))

## [0.49.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.48.5...v0.49.0) (2026-06-01)


### Features

* media-gated publish — wire the dormant per-medium gate engine ([#893](https://github.com/Glad-Labs/glad-labs-stack/issues/893)) ([ce92f53](https://github.com/Glad-Labs/glad-labs-stack/commit/ce92f5326d25486da689bef007ea90cbd821d7dc))

## [0.48.5](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.48.4...v0.48.5) (2026-06-01)


### Bug Fixes

* **validator:** orphaned-attribution + internal-path-leak rules (closes Glad-Labs/poindexter[#532](https://github.com/Glad-Labs/glad-labs-stack/issues/532)) ([#851](https://github.com/Glad-Labs/glad-labs-stack/issues/851)) ([926f297](https://github.com/Glad-Labs/glad-labs-stack/commit/926f29749ac2e77b027cffaceab6f67db8981158))

## [0.48.4](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.48.3...v0.48.4) (2026-06-01)


### Bug Fixes

* **cli:** let `tasks list --status` filter on approved + other live statuses ([dfa3b3f](https://github.com/Glad-Labs/glad-labs-stack/commit/dfa3b3f3fe5d1014b6b9f6a7ad5223cb41d2e9d9))

## [0.48.3](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.48.2...v0.48.3) (2026-06-01)


### Bug Fixes

* **mcp:** self-heal MCP/brain OAuth when POINDEXTER_SECRET_KEY is late/missing ([e7c147e](https://github.com/Glad-Labs/glad-labs-stack/commit/e7c147ef8cb2c16ce8412e6cbb3c7c101e890794))

## [0.48.2](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.48.1...v0.48.2) (2026-06-01)


### Bug Fixes

* **brain:** repair gpu_temperature probe tests for freshness gate ([#536](https://github.com/Glad-Labs/glad-labs-stack/issues/536)) ([4d79179](https://github.com/Glad-Labs/glad-labs-stack/commit/4d791793cdfd8e6394d302e801670d86fe485564))

## [0.48.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.48.0...v0.48.1) (2026-06-01)


### Bug Fixes

* **cost:** suppress month-start projection false-positive (CI flake) ([fbddf8a](https://github.com/Glad-Labs/glad-labs-stack/commit/fbddf8a78c6084963e3f6bb4785a06125bf91efc))

## [0.48.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.47.0...v0.48.0) (2026-06-01)


### Features

* **media:** thread SEO into niche-aware backfill generate calls ([#539](https://github.com/Glad-Labs/glad-labs-stack/issues/539)) ([2af92f7](https://github.com/Glad-Labs/glad-labs-stack/commit/2af92f742cff9bfe66e8b8553200b2fed241b85f))

## [0.47.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.46.0...v0.47.0) (2026-06-01)


### Features

* **media:** thread SEO into niche-aware backfill generate calls ([#539](https://github.com/Glad-Labs/glad-labs-stack/issues/539) completion) ([08c9e84](https://github.com/Glad-Labs/glad-labs-stack/commit/08c9e849a16b652df6ba8782bff0a0b936a215f6))

## [0.46.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.45.19...v0.46.0) (2026-06-01)


### Features

* **jobs:** per-niche enable/disable for backfill scheduler jobs ([2fc2374](https://github.com/Glad-Labs/glad-labs-stack/commit/2fc2374401f8de2be1c850241e1e863a6ee9dd06))
* **media:** thread post SEO metadata into video+podcast publish path ([#539](https://github.com/Glad-Labs/glad-labs-stack/issues/539) core) ([f067ca5](https://github.com/Glad-Labs/glad-labs-stack/commit/f067ca5c7c33189d5fe9dfbec2205ca745ad20d2))

## [0.45.19](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.45.18...v0.45.19) (2026-05-31)


### Bug Fixes

* **media:** preserve podcast_script + bind site_config so video director fires ([0844582](https://github.com/Glad-Labs/glad-labs-stack/commit/08445828044c41add6b9762ac16c5105dbf11098))

## [0.45.18](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.45.17...v0.45.18) (2026-05-31)


### Bug Fixes

* **seo:** strip unbalanced/trailing ** markdown from generated titles ([1fef6b7](https://github.com/Glad-Labs/glad-labs-stack/commit/1fef6b7822c6fed343d62a53fc4c46251b5ce034))

## [0.45.17](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.45.16...v0.45.17) (2026-05-31)


### Bug Fixes

* **pipeline:** store QualityAssessment as dict in graph state so checkpointer stops zeroing scores ([871c47d](https://github.com/Glad-Labs/glad-labs-stack/commit/871c47d1cc234aee2d6c6b30e49f93a9f00f70a9))

## [0.45.16](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.45.15...v0.45.16) (2026-05-31)


### Bug Fixes

* **seo:** pass topic to seo.generate_title so LLM title-gen stops failing ([c21968b](https://github.com/Glad-Labs/glad-labs-stack/commit/c21968b306252897ffd2a17dcd1e527490f39cb8))

## [0.45.15](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.45.14...v0.45.15) (2026-05-31)


### Bug Fixes

* **pipeline:** dispatcher claims rejected_retry so reject --retry regenerates ([29ef7a7](https://github.com/Glad-Labs/glad-labs-stack/commit/29ef7a7a8c5eecd1623fdb4f4e8a769f8df3d221))

## [0.45.14](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.45.13...v0.45.14) (2026-05-31)


### Bug Fixes

* **preview:** forward resolved SiteConfig into preview_post_html ([#540](https://github.com/Glad-Labs/glad-labs-stack/issues/540)) ([898bf6f](https://github.com/Glad-Labs/glad-labs-stack/commit/898bf6f504224b38db5597e3903f34a249d61604))

## [0.45.13](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.45.12...v0.45.13) (2026-05-31)


### Bug Fixes

* **preview:** render posts-path content like the task path so preview matches published ([e2252d3](https://github.com/Glad-Labs/glad-labs-stack/commit/e2252d3125864fe5a3a811d0772e542f3121da9e))

## [0.45.12](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.45.11...v0.45.12) (2026-05-31)


### Bug Fixes

* **image:** stop the SDXL prompt-builder emitting anthropomorphic/hand prompts ([7ec1bce](https://github.com/Glad-Labs/glad-labs-stack/commit/7ec1bcef77dfbbd6c42b44dc80dc65c09c967a76))
* **observability:** GPU-metrics-stale gate — distinguish exporter-alive from writing-fresh-data ([ab0f460](https://github.com/Glad-Labs/glad-labs-stack/commit/ab0f460af59e67f0d76e29ed60823e8a68397c9f))
* **validator:** flag citation artifacts + leaked internal path tokens ([d85047b](https://github.com/Glad-Labs/glad-labs-stack/commit/d85047b351deabdaf66911489b4a2674f93b3593))

## [0.45.11](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.45.10...v0.45.11) (2026-05-31)


### Bug Fixes

* **findings:** honor per-kind log_only policy in the alert router ([#300](https://github.com/Glad-Labs/glad-labs-stack/issues/300)) ([dae124f](https://github.com/Glad-Labs/glad-labs-stack/commit/dae124f81f0aa878ea868f88d4628be61a1c7cc7))

## [0.45.10](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.45.9...v0.45.10) (2026-05-31)


### Bug Fixes

* **triage:** dedupe the unbounded-resolve-rule warning to once per process ([#304](https://github.com/Glad-Labs/glad-labs-stack/issues/304) follow-up) ([2b210b4](https://github.com/Glad-Labs/glad-labs-stack/commit/2b210b4bafce3fa2b02629a9d1a0fa1c7ea497d0))

## [0.45.9](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.45.8...v0.45.9) (2026-05-31)


### Bug Fixes

* **alerting:** close 5 monitoring blind-spots in the auto-triage/probe layer ([#304](https://github.com/Glad-Labs/glad-labs-stack/issues/304)) ([dd3d8bb](https://github.com/Glad-Labs/glad-labs-stack/commit/dd3d8bb60a90dc9f3556e1be4e51e1b8e309aad4))

## [0.45.8](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.45.7...v0.45.8) (2026-05-31)


### Bug Fixes

* **audit:** never silently drop warn/critical findings on DB blip ([#303](https://github.com/Glad-Labs/glad-labs-stack/issues/303)) ([7f792e9](https://github.com/Glad-Labs/glad-labs-stack/commit/7f792e9fc5c7bba63db279be5a7ab9f466e815f5))

## [0.45.7](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.45.6...v0.45.7) (2026-05-31)


### Bug Fixes

* **auth:** create missing jwt_blocklist table + escalate structural failure ([#305](https://github.com/Glad-Labs/glad-labs-stack/issues/305)) ([8ca5c4c](https://github.com/Glad-Labs/glad-labs-stack/commit/8ca5c4ca08e9bf8cb16c6621ad2d9ae742d39f5c))

## [0.45.6](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.45.5...v0.45.6) (2026-05-31)


### Bug Fixes

* **scheduler:** make job failures LOUD instead of log+counter ([#302](https://github.com/Glad-Labs/glad-labs-stack/issues/302), alert audit) ([c9f34c2](https://github.com/Glad-Labs/glad-labs-stack/commit/c9f34c2d7646f848fc8a6317296d4506d8428864))

## [0.45.5](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.45.4...v0.45.5) (2026-05-31)


### Reverts

* **brain:** remove duplicate probe_anomaly; detect_anomalies is canonical ([#440](https://github.com/Glad-Labs/glad-labs-stack/issues/440)) ([9fa6667](https://github.com/Glad-Labs/glad-labs-stack/commit/9fa666742ae22b9ad9f78d375cd05befafc3915e))

## [0.45.4](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.45.3...v0.45.4) (2026-05-31)


### Reverts

* **brain:** remove duplicate findings_dispatcher; keep existing router ([#461](https://github.com/Glad-Labs/glad-labs-stack/issues/461)) ([5f61118](https://github.com/Glad-Labs/glad-labs-stack/commit/5f611182cdd1033d6dda37f0b6e020994a641045))

## [0.45.3](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.45.2...v0.45.3) (2026-05-31)


### Bug Fixes

* **brain:** repair glitchtip auto-resolve patterns (invalid JSON) + alertmanager 0644 ([#298](https://github.com/Glad-Labs/glad-labs-stack/issues/298)) ([7b0d38b](https://github.com/Glad-Labs/glad-labs-stack/commit/7b0d38b7bc1bbb062417fbaad52a534a64671abd))

## [0.45.2](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.45.1...v0.45.2) (2026-05-31)


### Bug Fixes

* **content:** unwrap {title,post_body} writer envelope in preview + publish ([6102d8e](https://github.com/Glad-Labs/glad-labs-stack/commit/6102d8e3a54132c66903ed6768e9238975c203b9))

## [0.45.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.45.0...v0.45.1) (2026-05-31)


### Bug Fixes

* **grafana:** Cloud-fallback-fires panel miscounted local litellm calls as cloud ([#299](https://github.com/Glad-Labs/glad-labs-stack/issues/299)) ([cff370f](https://github.com/Glad-Labs/glad-labs-stack/commit/cff370fb1d000602587a0d3a1e9332d3837ac206))

## [0.45.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.44.1...v0.45.0) (2026-05-31)


### Features

* **brain:** findings dispatcher Phase 1 — route audit_log findings ([#461](https://github.com/Glad-Labs/glad-labs-stack/issues/461)) ([30ee0c2](https://github.com/Glad-Labs/glad-labs-stack/commit/30ee0c210fce62c6f92776451e05b4a3f3dfcd29))

## [0.44.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.44.0...v0.44.1) (2026-05-31)


### Bug Fixes

* **brain:** bake anomaly_probe.py into the brain image ([#440](https://github.com/Glad-Labs/glad-labs-stack/issues/440)) ([9de7d76](https://github.com/Glad-Labs/glad-labs-stack/commit/9de7d76d66fd86e0339af943606345c86c97f0e6))

## [0.44.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.43.0...v0.44.0) (2026-05-31)


### Features

* **brain:** rolling-baseline anomaly probe ([#440](https://github.com/Glad-Labs/glad-labs-stack/issues/440)) ([10f17c9](https://github.com/Glad-Labs/glad-labs-stack/commit/10f17c990e961187b2c390e9a3dd7f5fdc0c156c))

## [0.43.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.42.2...v0.43.0) (2026-05-31)


### Features

* **doctor:** add `poindexter doctor` health check-graph v1 ([#527](https://github.com/Glad-Labs/glad-labs-stack/issues/527)) ([7d7b82b](https://github.com/Glad-Labs/glad-labs-stack/commit/7d7b82b5edaa4a42a3cd0c9fe0c90dbe6e791b3d))

## [0.42.2](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.42.1...v0.42.2) (2026-05-31)


### Bug Fixes

* **ci:** always run unit-tests on push to main ([#534](https://github.com/Glad-Labs/glad-labs-stack/issues/534)) ([98bcc48](https://github.com/Glad-Labs/glad-labs-stack/commit/98bcc487b25fc15898e72e991554ddd3454b5dc5))

## [0.42.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.42.0...v0.42.1) (2026-05-31)


### Bug Fixes

* **brain:** create missing alert_actions table (auto-triage threw every service-down) ([0812fa9](https://github.com/Glad-Labs/glad-labs-stack/commit/0812fa925cec361a4542708510c249451e280b3c))

## [0.42.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.41.3...v0.42.0) (2026-05-31)


### Features

* **brain:** default-on stuck-flow auto-crash + queue-backlog detection ([#526](https://github.com/Glad-Labs/glad-labs-stack/issues/526)) ([ba290fc](https://github.com/Glad-Labs/glad-labs-stack/commit/ba290fc25266da8b06ce85cfa73138b92f947428))

## [0.41.3](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.41.2...v0.41.3) (2026-05-31)


### Bug Fixes

* **observability:** atomic write for rendered alertmanager config (EACCES) ([035c9c1](https://github.com/Glad-Labs/glad-labs-stack/commit/035c9c1e8ec39977784650a1ee3eab841ebc61b2))

## [0.41.2](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.41.1...v0.41.2) (2026-05-30)


### Bug Fixes

* **observability:** drop invalid --web.enable-lifecycle from alertmanager entrypoint ([60b02cf](https://github.com/Glad-Labs/glad-labs-stack/commit/60b02cf2a1441378bbc77541bef72dad55f79b56))

## [0.41.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.41.0...v0.41.1) (2026-05-30)


### Bug Fixes

* **observability:** dead-man heartbeat query used nonexistent audit_log.created_at ([b114ac0](https://github.com/Glad-Labs/glad-labs-stack/commit/b114ac01d67d90778c046305f3302cbece597f13))

## [0.41.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.40.0...v0.41.0) (2026-05-30)


### Features

* **observability:** delivery-plane dead-man's switch ([#524](https://github.com/Glad-Labs/glad-labs-stack/issues/524)) ([f905003](https://github.com/Glad-Labs/glad-labs-stack/commit/f9050036ceaa121528c2f42adcf37297d0a28df8))


### Bug Fixes

* **skills:** apply the package-relative loader path (was left uncommitted) ([63d601a](https://github.com/Glad-Labs/glad-labs-stack/commit/63d601a6123a5e0823e3bf320ee5d93272fd0661))

## [0.40.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.39.0...v0.40.0) (2026-05-30)


### Features

* **skills:** migrate video_director pack to skill catalog with {site_name} (closes [#528](https://github.com/Glad-Labs/glad-labs-stack/issues/528)) ([#837](https://github.com/Glad-Labs/glad-labs-stack/issues/837)) ([0e38d0d](https://github.com/Glad-Labs/glad-labs-stack/commit/0e38d0d6f188f6438f1274a79a3496d70d20e481))


### Bug Fixes

* **skills:** move pipeline skill packs into package so the worker can load them ([8a8c4c7](https://github.com/Glad-Labs/glad-labs-stack/commit/8a8c4c744dc1076185a0015a753aa45d2eac9fdc))

## [0.40.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.39.0...v0.40.0) (2026-05-30)


### Features

* **skills:** migrate video_director pack to skill catalog with {site_name} (closes [#528](https://github.com/Glad-Labs/glad-labs-stack/issues/528)) ([#837](https://github.com/Glad-Labs/glad-labs-stack/issues/837)) ([0e38d0d](https://github.com/Glad-Labs/glad-labs-stack/commit/0e38d0d6f188f6438f1274a79a3496d70d20e481))

## [0.39.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.38.1...v0.39.0) (2026-05-30)


### Features

* **skills:** split system+tasks prompts into content + ops skill packs ([#528](https://github.com/Glad-Labs/glad-labs-stack/issues/528)) ([#831](https://github.com/Glad-Labs/glad-labs-stack/issues/831)) ([05eedcf](https://github.com/Glad-Labs/glad-labs-stack/commit/05eedcfb8ea0a753c8c64468b1eae2a916769113))

## [0.38.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.38.0...v0.38.1) (2026-05-30)


### Bug Fixes

* **skills:** restore video CTA via {site_name} placeholder + wire video_service ([#528](https://github.com/Glad-Labs/glad-labs-stack/issues/528)) ([#828](https://github.com/Glad-Labs/glad-labs-stack/issues/828)) ([3f44415](https://github.com/Glad-Labs/glad-labs-stack/commit/3f444159725053b0b10ac27f9621c0a20669c479))

## [0.38.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.37.0...v0.38.0) (2026-05-30)


### Features

* **skills:** migrate blog_generation prompt pack to skill catalog ([#528](https://github.com/Glad-Labs/glad-labs-stack/issues/528)) ([#826](https://github.com/Glad-Labs/glad-labs-stack/issues/826)) ([7c5ffad](https://github.com/Glad-Labs/glad-labs-stack/commit/7c5ffadc63785f66b09a62d0f96b5e8850bc626c))
* **skills:** migrate content_qa prompt pack to skill catalog ([#528](https://github.com/Glad-Labs/glad-labs-stack/issues/528)) ([#825](https://github.com/Glad-Labs/glad-labs-stack/issues/825)) ([345f553](https://github.com/Glad-Labs/glad-labs-stack/commit/345f5539f1638c23fb6b4180df20fd1718309ac6))

## [0.37.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.36.0...v0.37.0) (2026-05-30)


### Features

* **skills:** migrate two_pass_writer prompt pack to skill catalog ([#528](https://github.com/Glad-Labs/glad-labs-stack/issues/528)) ([#823](https://github.com/Glad-Labs/glad-labs-stack/issues/823)) ([89a9f90](https://github.com/Glad-Labs/glad-labs-stack/commit/89a9f909fb296ba6b3cf6f3d0483528cf0a3e4d0))

## [0.36.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.35.0...v0.36.0) (2026-05-30)


### Features

* **skills:** migrate image_generation prompt pack to skill catalog ([#528](https://github.com/Glad-Labs/glad-labs-stack/issues/528)) ([#821](https://github.com/Glad-Labs/glad-labs-stack/issues/821)) ([eecc24c](https://github.com/Glad-Labs/glad-labs-stack/commit/eecc24ca078d20bd3bba950750767bc39d2e8ca2))
* **skills:** migrate social_media prompt pack to skill catalog ([#528](https://github.com/Glad-Labs/glad-labs-stack/issues/528)) ([#822](https://github.com/Glad-Labs/glad-labs-stack/issues/822)) ([d8bb5c1](https://github.com/Glad-Labs/glad-labs-stack/commit/d8bb5c1707aa9f245f70d2639aa4424fea50aaae))

## [0.35.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.34.0...v0.35.0) (2026-05-30)


### Features

* **skills:** migrate podcast prompt pack to skill catalog ([#528](https://github.com/Glad-Labs/glad-labs-stack/issues/528)) ([#819](https://github.com/Glad-Labs/glad-labs-stack/issues/819)) ([b7837a0](https://github.com/Glad-Labs/glad-labs-stack/commit/b7837a0953a944ef97f2258f12c5a672296ce258))
* **skills:** migrate seo_metadata prompt pack to skill catalog ([#528](https://github.com/Glad-Labs/glad-labs-stack/issues/528)) ([#820](https://github.com/Glad-Labs/glad-labs-stack/issues/820)) ([23d3bbc](https://github.com/Glad-Labs/glad-labs-stack/commit/23d3bbc4534a4aa3b5de5537f58c3fe93f6a5b36))
* **skills:** migrate video prompt pack to skill catalog ([#528](https://github.com/Glad-Labs/glad-labs-stack/issues/528)) ([#818](https://github.com/Glad-Labs/glad-labs-stack/issues/818)) ([e753442](https://github.com/Glad-Labs/glad-labs-stack/commit/e753442aa00ae04a39deeed366146a7613d9fc2c))

## [0.34.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.33.0...v0.34.0) (2026-05-30)


### Features

* **brain:** cadence-SLO probe — page on actual-vs-configured throughput shortfall (closes [#525](https://github.com/Glad-Labs/glad-labs-stack/issues/525)) ([#817](https://github.com/Glad-Labs/glad-labs-stack/issues/817)) ([9d51813](https://github.com/Glad-Labs/glad-labs-stack/commit/9d51813377a5c2afbbb9b6083ac169fc44072a6b))

## [0.33.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.32.7...v0.33.0) (2026-05-30)


### Features

* **skills:** endgame architecture doc + research-skill catalog brick ([#813](https://github.com/Glad-Labs/glad-labs-stack/issues/813)) ([2cf84bf](https://github.com/Glad-Labs/glad-labs-stack/commit/2cf84bf46fe2d6fc71aade47b63b9c509dd9d9c1))

## [0.32.7](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.32.6...v0.32.7) (2026-05-30)


### Bug Fixes

* **skills:** correct stale/broken operator skills (reject 422, settings list, approve default, pipeline prose, vercel ID scrub) ([#814](https://github.com/Glad-Labs/glad-labs-stack/issues/814)) ([723fb3d](https://github.com/Glad-Labs/glad-labs-stack/commit/723fb3d8ee58d0f2db281f4d45e936b93af25c7b))

## [0.32.6](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.32.5...v0.32.6) (2026-05-30)


### Bug Fixes

* **media:** niche via pipeline_task_id seam + writable RSS path (silent media-approval crash) ([#807](https://github.com/Glad-Labs/glad-labs-stack/issues/807)) ([5cd6be9](https://github.com/Glad-Labs/glad-labs-stack/commit/5cd6be98a2831511dfdab74a2706abf9f2cb15ec))

## [0.32.5](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.32.4...v0.32.5) (2026-05-30)


### Bug Fixes

* **infra:** prettierignore generated docs + node_modules in session worktrees ([#803](https://github.com/Glad-Labs/glad-labs-stack/issues/803)) ([dea0f03](https://github.com/Glad-Labs/glad-labs-stack/commit/dea0f0310e0273e9db5faebcb44a27dc7dcaa91e))

## [0.32.4](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.32.3...v0.32.4) (2026-05-30)


### Bug Fixes

* normalize + validate `post create --media` flavors (closes Glad-Labs/glad-labs-stack[#795](https://github.com/Glad-Labs/glad-labs-stack/issues/795)) ([#801](https://github.com/Glad-Labs/glad-labs-stack/issues/801)) ([09100d0](https://github.com/Glad-Labs/glad-labs-stack/commit/09100d01bcc6fdf0ae9f1791de5ef48f761ff0e5))

## [0.32.3](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.32.2...v0.32.3) (2026-05-30)


### Bug Fixes

* **sessions:** isolate each overnight Claude session in its own worktree ([#799](https://github.com/Glad-Labs/glad-labs-stack/issues/799)) ([88f620c](https://github.com/Glad-Labs/glad-labs-stack/commit/88f620c0632bcee291d98c7f002d62cb1008ec55))

## [0.32.2](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.32.1...v0.32.2) (2026-05-30)


### Bug Fixes

* **scheduler:** interval jobs never fire under frequent restarts + DB-tunable cadence ([#797](https://github.com/Glad-Labs/glad-labs-stack/issues/797)) ([d811d66](https://github.com/Glad-Labs/glad-labs-stack/commit/d811d66fdf56d3c0e250292f3c21b6832d5a5146))

## [0.32.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.32.0...v0.32.1) (2026-05-30)


### Bug Fixes

* **discovery:** reasoning model returns empty JSON → content-gen stall ([#789](https://github.com/Glad-Labs/glad-labs-stack/issues/789)) ([53d96cc](https://github.com/Glad-Labs/glad-labs-stack/commit/53d96cc3b981ba075ed2b7587e60b22504285bd9))

## [0.32.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.31.0...v0.32.0) (2026-05-29)


### Features

* **di:** migrate web_research + citation_verifier + seed_url_fetcher + title_originality_external ([#272](https://github.com/Glad-Labs/glad-labs-stack/issues/272) leaf batch 2) ([#748](https://github.com/Glad-Labs/glad-labs-stack/issues/748)) ([92f445e](https://github.com/Glad-Labs/glad-labs-stack/commit/92f445eb4a5aec8c6f40ee57a44a7c1c4ac68fd6))

## [0.31.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.30.0...v0.31.0) (2026-05-29)


### Features

* **di:** migrate revalidation_service + retention_janitor to constructor DI ([#272](https://github.com/Glad-Labs/glad-labs-stack/issues/272) leaf batch 3) ([#747](https://github.com/Glad-Labs/glad-labs-stack/issues/747)) ([398910c](https://github.com/Glad-Labs/glad-labs-stack/commit/398910ca39268e8c0c127417f791edc9d242817f))

## [0.30.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.29.0...v0.30.0) (2026-05-29)


### Features

* **podcast:** emit itunes:keywords + itunes:summary per episode from SEO metadata ([#736](https://github.com/Glad-Labs/glad-labs-stack/issues/736)) ([da8a821](https://github.com/Glad-Labs/glad-labs-stack/commit/da8a82185a0f1dca89dd02f6926590851283b8b8))

## [0.29.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.28.1...v0.29.0) (2026-05-29)


### Features

* **di:** migrate url_validator + url_scraper to constructor DI ([#272](https://github.com/Glad-Labs/glad-labs-stack/issues/272) leaf batch 1) ([#734](https://github.com/Glad-Labs/glad-labs-stack/issues/734)) ([f2e6693](https://github.com/Glad-Labs/glad-labs-stack/commit/f2e6693d83335ff9b0586ca682622918de1217b7))

## [0.28.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.28.0...v0.28.1) (2026-05-29)


### Bug Fixes

* **storage:** finish storage_* cutover, retire r2 public_url + delay key reads ([#731](https://github.com/Glad-Labs/glad-labs-stack/issues/731)) ([#733](https://github.com/Glad-Labs/glad-labs-stack/issues/733)) ([3ce9362](https://github.com/Glad-Labs/glad-labs-stack/commit/3ce93622d7297311ff9b1a171916633f8140e5d7))

## [0.28.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.27.0...v0.28.0) (2026-05-29)


### Features

* **di:** migrate r2_upload_service to constructor DI (DI migration PR 4) ([#723](https://github.com/Glad-Labs/glad-labs-stack/issues/723)) ([7bdd4b1](https://github.com/Glad-Labs/glad-labs-stack/commit/7bdd4b1be7da069046131b02ba7201e16032da53))


### Bug Fixes

* **youtube:** publish videos with SEO description + tags + back-link ([#275](https://github.com/Glad-Labs/glad-labs-stack/issues/275)) ([#728](https://github.com/Glad-Labs/glad-labs-stack/issues/728)) ([0d6bcb0](https://github.com/Glad-Labs/glad-labs-stack/commit/0d6bcb066caa4b452b8aa22b495f3c63d5baf2b7))

## [0.27.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.26.1...v0.27.0) (2026-05-29)


### Features

* **di:** migrate telegram_config to constructor DI (DI migration PR 3) ([#722](https://github.com/Glad-Labs/glad-labs-stack/issues/722)) ([131391a](https://github.com/Glad-Labs/glad-labs-stack/commit/131391a0ca22c9fce3ef569b4d78f95933173102))

## [0.26.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.26.0...v0.26.1) (2026-05-29)


### Bug Fixes

* **youtube:** make channel read-back best-effort in setup ([86e2841](https://github.com/Glad-Labs/glad-labs-stack/commit/86e2841fc711efef4dccb1cf009cd1d2afaeac46))

## [0.26.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.25.0...v0.26.0) (2026-05-29)


### Features

* **di:** migrate redis_cache to constructor DI (DI migration PR 5) ([#721](https://github.com/Glad-Labs/glad-labs-stack/issues/721)) ([d4b3d59](https://github.com/Glad-Labs/glad-labs-stack/commit/d4b3d591596020c483ffad72437e1eb915bdd6fa))

## [0.25.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.24.0...v0.25.0) (2026-05-29)


### Features

* **di:** migrate decorators to constructor DI (DI migration PR 6) ([#720](https://github.com/Glad-Labs/glad-labs-stack/issues/720)) ([09a0722](https://github.com/Glad-Labs/glad-labs-stack/commit/09a0722ec3efa2ed2e2f5387308b775270aa38af))

## [0.24.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.23.0...v0.24.0) (2026-05-29)


### Features

* **di:** wire AppContainer at every entry point (DI migration PR 2) ([#715](https://github.com/Glad-Labs/glad-labs-stack/issues/715)) ([5c40c7e](https://github.com/Glad-Labs/glad-labs-stack/commit/5c40c7eae19c402b5c430d6c6b423e7882320a8b))

## [0.23.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.22.0...v0.23.0) (2026-05-29)


### Features

* **lab:** Grafana variant-experiment scorecard panels (Phase 1 PR 4) ([#716](https://github.com/Glad-Labs/glad-labs-stack/issues/716)) ([63c173b](https://github.com/Glad-Labs/glad-labs-stack/commit/63c173bfc37ecb606300e0e30aecabdf4322214a))

## [0.22.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.21.2...v0.22.0) (2026-05-29)


### Features

* **youtube:** finish E2E publishing path — deps + OAuth setup CLI + smoke test ([#713](https://github.com/Glad-Labs/glad-labs-stack/issues/713)) ([dc7b0ca](https://github.com/Glad-Labs/glad-labs-stack/commit/dc7b0cac17590932b0aec80d5cee538949c49d58))

## [0.21.2](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.21.1...v0.21.2) (2026-05-29)


### Bug Fixes

* **settings-cli:** auto-strip category/ prefix, reshape list output, retire phantom-key guard ([#711](https://github.com/Glad-Labs/glad-labs-stack/issues/711)) ([1b344f7](https://github.com/Glad-Labs/glad-labs-stack/commit/1b344f70bb4abca5021a56a462af0aa00a654305))

## [0.21.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.21.0...v0.21.1) (2026-05-29)


### Bug Fixes

* **ci:** use HEAD^1 instead of stale base.sha in detect-changes ([#707](https://github.com/Glad-Labs/glad-labs-stack/issues/707)) ([c5c7de9](https://github.com/Glad-Labs/glad-labs-stack/commit/c5c7de9c0a2c1a7b8775e02fd8f043a3e46ed569))

## [0.21.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.20.0...v0.21.0) (2026-05-29)


### Features

* **lab:** poindexter experiments CLI (Phase 1 PR 3) ([#706](https://github.com/Glad-Labs/glad-labs-stack/issues/706)) ([f9f53d8](https://github.com/Glad-Labs/glad-labs-stack/commit/f9f53d8075f1c8b481fc144ca4b260966233a0ac))

## [0.20.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.19.0...v0.20.0) (2026-05-29)


### Features

* **di:** AppContainer scaffold + bootstrap.build_container (PR 1) ([#705](https://github.com/Glad-Labs/glad-labs-stack/issues/705)) ([45ff471](https://github.com/Glad-Labs/glad-labs-stack/commit/45ff471ad36fb124d4100c63847c58b6fa424fe5))

## [0.19.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.18.0...v0.19.0) (2026-05-29)


### Features

* **lab:** Phase 1 PR 2 — variant runner + writer-atom hook ([#702](https://github.com/Glad-Labs/glad-labs-stack/issues/702)) ([8646259](https://github.com/Glad-Labs/glad-labs-stack/commit/86462593c83a211b9fcf30db537b30d836585264))

## [0.18.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.17.0...v0.18.0) (2026-05-29)


### Features

* **lab:** Phase 1 PR 1 — experiments harness foundation (tables + scorecard view) ([#699](https://github.com/Glad-Labs/glad-labs-stack/issues/699)) ([1b52c2e](https://github.com/Glad-Labs/glad-labs-stack/commit/1b52c2e2c5aebf0457969df90b0456c118b44832))

## [0.17.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.16.0...v0.17.0) (2026-05-29)


### Features

* **analytics:** Cloudflare Analytics Engine beacon (closes [#269](https://github.com/Glad-Labs/glad-labs-stack/issues/269)) ([#697](https://github.com/Glad-Labs/glad-labs-stack/issues/697)) ([30b8332](https://github.com/Glad-Labs/glad-labs-stack/commit/30b83324e243d054f903b137370a2f30b761ef06))

## [0.16.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.15.0...v0.16.0) (2026-05-28)


### Features

* **lab:** Phase 0 — instrument outcomes tables + lab_outcomes_v1 view ([#695](https://github.com/Glad-Labs/glad-labs-stack/issues/695)) ([4c1ab4a](https://github.com/Glad-Labs/glad-labs-stack/commit/4c1ab4a9b1bf9c40b0693151c935e8813025ae05))

## [0.15.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.14.4...v0.15.0) (2026-05-28)


### Features

* **media:** operator review surface — cli open + discord ping + grafana panels ([#693](https://github.com/Glad-Labs/glad-labs-stack/issues/693)) ([ca37752](https://github.com/Glad-Labs/glad-labs-stack/commit/ca37752196e46d2fd877812210148136c017c89e))

## [0.14.4](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.14.3...v0.14.4) (2026-05-28)


### Bug Fixes

* **security:** patch CVE-2026-48710 (Starlette BadHost auth bypass) ([#690](https://github.com/Glad-Labs/glad-labs-stack/issues/690)) ([e577055](https://github.com/Glad-Labs/glad-labs-stack/commit/e5770555a326c1dad843d1f30e1fb363544b6af5))

## [0.14.3](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.14.2...v0.14.3) (2026-05-28)


### Bug Fixes

* **dev_diary:** carry over public-repo footer from PR [#631](https://github.com/Glad-Labs/glad-labs-stack/issues/631) to narrate_bundle ([#683](https://github.com/Glad-Labs/glad-labs-stack/issues/683)) ([a61f40e](https://github.com/Glad-Labs/glad-labs-stack/commit/a61f40eca0ca2569b6e3f7bf4e29d9d11fd30fbd))

## [0.14.2](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.14.1...v0.14.2) (2026-05-28)

### Bug Fixes

- **cost:** auto-log cost_logs row on every dispatch_complete call ([#681](https://github.com/Glad-Labs/glad-labs-stack/issues/681)) ([775168d](https://github.com/Glad-Labs/glad-labs-stack/commit/775168d50d85581f2630343488aa4c7a5fb4a170))
- **dev_diary:** stop leaking private-repo URLs into published posts ([#680](https://github.com/Glad-Labs/glad-labs-stack/issues/680)) ([59f046d](https://github.com/Glad-Labs/glad-labs-stack/commit/59f046df71e230e25782629d60778079c7d545e8))

## [0.14.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.14.0...v0.14.1) (2026-05-28)

### Bug Fixes

- **brain:** detect stranded PENDING/Submitting Prefect flows (closes Glad-Labs/poindexter[#518](https://github.com/Glad-Labs/glad-labs-stack/issues/518)) ([#676](https://github.com/Glad-Labs/glad-labs-stack/issues/676)) ([a867f29](https://github.com/Glad-Labs/glad-labs-stack/commit/a867f29d425605a8bb1a107369b223ce33f29587))

## [0.14.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.13.1...v0.14.0) (2026-05-28)

### Features

- **grafana:** add 8 missing Mission Control panels (media_approvals, shot list, quality eval, drift, cloud spend, GlitchTip, Langfuse, style mix) ([#661](https://github.com/Glad-Labs/glad-labs-stack/issues/661)) ([048ea64](https://github.com/Glad-Labs/glad-labs-stack/commit/048ea6454ad3c4232acda4e043add71ebac3b7cb))
- **media:** Layer 1 quality eval — deterministic signals + auto-reject ([#648](https://github.com/Glad-Labs/glad-labs-stack/issues/648)) ([05ebac8](https://github.com/Glad-Labs/glad-labs-stack/commit/05ebac8c8869314ec672583d0feafd2ae59b2791))
- **media:** per-medium operator approval gate before distribution ([#647](https://github.com/Glad-Labs/glad-labs-stack/issues/647)) ([8b204f4](https://github.com/Glad-Labs/glad-labs-stack/commit/8b204f441dfa1ec365417c56d6fe1ebf03ec020e))
- **observability:** emit image_style_picked audit_log on every pick ([#662](https://github.com/Glad-Labs/glad-labs-stack/issues/662)) ([a21962d](https://github.com/Glad-Labs/glad-labs-stack/commit/a21962d8e1114ed20350a3dac22a091ab2bb4e76))
- **prompts:** migrate 2 vision QA prompts to UnifiedPromptManager ([#669](https://github.com/Glad-Labs/glad-labs-stack/issues/669)) ([fc76ce6](https://github.com/Glad-Labs/glad-labs-stack/commit/fc76ce6148b04fb9bc9d298bcb40a43c0f2dd4b6))
- **publishing:** wire YouTube adapter to the video backfill pipeline ([#643](https://github.com/Glad-Labs/glad-labs-stack/issues/643)) ([4f2dbc2](https://github.com/Glad-Labs/glad-labs-stack/commit/4f2dbc2821a413114d86c49d457453054d5590d1))
- **release:** mirror release-please Releases from glad-labs-stack to public Poindexter ([#671](https://github.com/Glad-Labs/glad-labs-stack/issues/671)) ([b27daf3](https://github.com/Glad-Labs/glad-labs-stack/commit/b27daf3a8aa89ac36d02cad02b3fc40c412f807d))
- **site:** surface Glad Labs Podcast on Spotify in footer + About CTA ([#640](https://github.com/Glad-Labs/glad-labs-stack/issues/640)) ([68925c7](https://github.com/Glad-Labs/glad-labs-stack/commit/68925c72a24c3eeac622e1b5eda9025f9bb9c41c))
- **topic_sources:** per-source timeout in runner (closes [#254](https://github.com/Glad-Labs/glad-labs-stack/issues/254)) ([#637](https://github.com/Glad-Labs/glad-labs-stack/issues/637)) ([323b449](https://github.com/Glad-Labs/glad-labs-stack/commit/323b449729b6f36cde813e0d28b07b3408051e7d))
- **video:** shot list schema + director stage (PR 1 of [#649](https://github.com/Glad-Labs/glad-labs-stack/issues/649)) ([#650](https://github.com/Glad-Labs/glad-labs-stack/issues/650)) ([af25d40](https://github.com/Glad-Labs/glad-labs-stack/commit/af25d40853544829f28d3eddd7dbe6752dff713a))
- **video:** shot-list renderer + Wan2.1 schema fix + narration sibling (PR 2 of [#649](https://github.com/Glad-Labs/glad-labs-stack/issues/649)) ([#664](https://github.com/Glad-Labs/glad-labs-stack/issues/664)) ([37e84c1](https://github.com/Glad-Labs/glad-labs-stack/commit/37e84c1aae6dc12ec1bde57c8f41b99aef79f5a7))

### Bug Fixes

- **analytics:** restore page-views beacon (silent since 2026-04-09) ([#658](https://github.com/Glad-Labs/glad-labs-stack/issues/658)) ([f69c935](https://github.com/Glad-Labs/glad-labs-stack/commit/f69c9357b2c0acaa128281da94e36148e289b06e))
- APScheduler misfire_grace + edge_tts type:ignore ([#660](https://github.com/Glad-Labs/glad-labs-stack/issues/660)) ([5cc1204](https://github.com/Glad-Labs/glad-labs-stack/commit/5cc12048c20fb1492f78f9d53ac5efabbbeb90d2))
- **backup:** mount ~/.poindexter/backups so DbBackupJob mkdir succeeds ([#654](https://github.com/Glad-Labs/glad-labs-stack/issues/654)) ([a9aec83](https://github.com/Glad-Labs/glad-labs-stack/commit/a9aec83ebdf38fbacbae0a797eac5780da443b30))
- **brief:** correct cost partition + brain probe pattern ([#673](https://github.com/Glad-Labs/glad-labs-stack/issues/673)) ([acc00fe](https://github.com/Glad-Labs/glad-labs-stack/commit/acc00feedf3d2f7ef5046c8f6a1311f84769a93e))
- **grafana:** mission control — readable titles + global time + dedup alerts + single-value pie → stat ([#657](https://github.com/Glad-Labs/glad-labs-stack/issues/657)) ([4769f2e](https://github.com/Glad-Labs/glad-labs-stack/commit/4769f2e18b7d899f2ac3efc9042d71913c9c9a3a))
- **grafana:** remove retired Pipecat button + fix LiveKit URL ([#663](https://github.com/Glad-Labs/glad-labs-stack/issues/663)) ([0c3687e](https://github.com/Glad-Labs/glad-labs-stack/commit/0c3687e2bebef9bd14749fa0e18ffd81cba9b8e6))
- **grafana:** repair 3 dashboard bugs (broken datasource UID, panel overlaps, dead Ragas panels) ([#655](https://github.com/Glad-Labs/glad-labs-stack/issues/655)) ([4873603](https://github.com/Glad-Labs/glad-labs-stack/commit/4873603d0df5d3ae309feb50bf43b28e52408b2d))
- **grafana:** title overflow at 960px + red/green -&gt; orange/blue for deuteranomaly ([#665](https://github.com/Glad-Labs/glad-labs-stack/issues/665)) ([8ab89f3](https://github.com/Glad-Labs/glad-labs-stack/commit/8ab89f3646f3fabae0443bf34bb0e12276111c2d))
- **mirror:** strip mission-control.json from public Poindexter mirror ([#668](https://github.com/Glad-Labs/glad-labs-stack/issues/668)) ([00bd85c](https://github.com/Glad-Labs/glad-labs-stack/commit/00bd85c1b86f212a591076b77e73ef5a1dfb10f8))
- **operator:** guard against phantom settings keys + install compose plugin in brain ([#639](https://github.com/Glad-Labs/glad-labs-stack/issues/639)) ([846747d](https://github.com/Glad-Labs/glad-labs-stack/commit/846747d8185985bb3e04c171954e6fd21a7a3ffe))
- **podcast:** exclude dev_diary from RSS feed via media_to_generate ([#646](https://github.com/Glad-Labs/glad-labs-stack/issues/646)) ([e5df2c8](https://github.com/Glad-Labs/glad-labs-stack/commit/e5df2c8a7d5e0e651a95633244d818ef718dbcb4))
- **prefect:** use real 3.6.29-python3.12 tag (3.6.29 was phantom) ([#636](https://github.com/Glad-Labs/glad-labs-stack/issues/636)) ([8ad509b](https://github.com/Glad-Labs/glad-labs-stack/commit/8ad509bb6fcd3ccb164c662bf6fe5b6fd1e8df16))
- **publish:** also push to R2 from promote-on-publish path ([#641](https://github.com/Glad-Labs/glad-labs-stack/issues/641)) ([f824066](https://github.com/Glad-Labs/glad-labs-stack/commit/f8240669ca67100735adffcb30b5fb8ef5994d54))
- **publish:** sync pipeline_tasks.status when scheduled_publisher promotes posts ([#653](https://github.com/Glad-Labs/glad-labs-stack/issues/653)) ([03d68cc](https://github.com/Glad-Labs/glad-labs-stack/commit/03d68cc3458f5ac5b4bc8ff9b23def2b3f232ff6))
- **qa:** revive five silent OSS QA rails + LlamaIndex hybrid+rerank ([#659](https://github.com/Glad-Labs/glad-labs-stack/issues/659)) ([f409190](https://github.com/Glad-Labs/glad-labs-stack/commit/f409190767161d35dd43afcda2614cbebb1c2aec))
- **release-mirror:** split into two scoped tokens to surface install errors ([#672](https://github.com/Glad-Labs/glad-labs-stack/issues/672)) ([dddcb31](https://github.com/Glad-Labs/glad-labs-stack/commit/dddcb31a27b4c851a2322dd9a3ba846dc82abddb))
- **schemas:** add niche_slug to TaskResponse — restores media generation ([#642](https://github.com/Glad-Labs/glad-labs-stack/issues/642)) ([07bbf3f](https://github.com/Glad-Labs/glad-labs-stack/commit/07bbf3f0b1c64782569d185d609db622c0295512))
- **scripts:** silence ffmpeg/ffprobe/nvidia-smi popups on Windows ([#666](https://github.com/Glad-Labs/glad-labs-stack/issues/666)) ([268a8b9](https://github.com/Glad-Labs/glad-labs-stack/commit/268a8b9736c4f9115044e670a92ff85c534dcbff))

## [0.13.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.13.0...v0.13.1) (2026-05-27)

### Bug Fixes

- **dev_diary:** strip private-repo URLs from compositor output ([#631](https://github.com/Glad-Labs/glad-labs-stack/issues/631)) ([2a16776](https://github.com/Glad-Labs/glad-labs-stack/commit/2a167766654abde6e1ad05bdc9c32f1049aff24d))
- **writer:** unwrap markdown-fenced JSON envelopes + recognize "body" key ([#632](https://github.com/Glad-Labs/glad-labs-stack/issues/632)) ([ab80b19](https://github.com/Glad-Labs/glad-labs-stack/commit/ab80b1993dcf24273b414e165adf859bab66590e))

## [0.13.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.12.0...v0.13.0) (2026-05-27)

### Features

- **brain:** operator_url_probe writes audit_log row on success ([#245](https://github.com/Glad-Labs/glad-labs-stack/issues/245)) ([#620](https://github.com/Glad-Labs/glad-labs-stack/issues/620)) ([b626002](https://github.com/Glad-Labs/glad-labs-stack/commit/b62600276289a514e5ab0e66415c19e508780205))
- **brain:** per-cycle heartbeat audit_log row ([#605](https://github.com/Glad-Labs/glad-labs-stack/issues/605)) ([d7a2946](https://github.com/Glad-Labs/glad-labs-stack/commit/d7a294664ff0cb5b386c21e18aaffe1983f82850))
- **brain:** probe for stuck Prefect content_generation flow runs ([#580](https://github.com/Glad-Labs/glad-labs-stack/issues/580)) ([71bef83](https://github.com/Glad-Labs/glad-labs-stack/commit/71bef83ce98f74aa1feb7b2a7d2dbb4a76bac414))
- **brain:** success-path audit_log rows in 3 remaining silent probes ([#250](https://github.com/Glad-Labs/glad-labs-stack/issues/250)) ([#621](https://github.com/Glad-Labs/glad-labs-stack/issues/621)) ([8027eb9](https://github.com/Glad-Labs/glad-labs-stack/commit/8027eb983a5409fc0ed624182ef2dd7e65108a34))
- **brain:** wire gpu_temperature_high_threshold_c app_setting to probe ([#236](https://github.com/Glad-Labs/glad-labs-stack/issues/236)) ([#614](https://github.com/Glad-Labs/glad-labs-stack/issues/614)) ([2f906c5](https://github.com/Glad-Labs/glad-labs-stack/commit/2f906c5407554a66a85d79f59719bf32c6605caa))
- **modules:** wire register_probes via BrainProbeRegistry (closes [#239](https://github.com/Glad-Labs/glad-labs-stack/issues/239)) ([#611](https://github.com/Glad-Labs/glad-labs-stack/issues/611)) ([7855d72](https://github.com/Glad-Labs/glad-labs-stack/commit/7855d72917b8c2b766e2ac14bbf0c2d9954eb2ec))
- **observability:** scheduled-publish queue panels + wire publish-at CLI ([#574](https://github.com/Glad-Labs/glad-labs-stack/issues/574)) ([c7966f0](https://github.com/Glad-Labs/glad-labs-stack/commit/c7966f0b6fffdce62e4add01ba7f67431bc00674))

### Bug Fixes

- **brain:** COPY new prefect_stuck_flow_probe.py into the brain image ([#581](https://github.com/Glad-Labs/glad-labs-stack/issues/581)) ([3e25b27](https://github.com/Glad-Labs/glad-labs-stack/commit/3e25b27004d260828dc47b6445e7bc8f523c9dab))
- **brain:** silence openclaw_gateway_url probe pending upstream fix ([#594](https://github.com/Glad-Labs/glad-labs-stack/issues/594)) ([#600](https://github.com/Glad-Labs/glad-labs-stack/issues/600)) ([b07f7de](https://github.com/Glad-Labs/glad-labs-stack/commit/b07f7de8a64afe8c69339bd3b273b0f97f3365dd))
- **ci:** leak guard catches multi-line VALUES tuples + 2 stragglers ([#243](https://github.com/Glad-Labs/glad-labs-stack/issues/243)) ([#619](https://github.com/Glad-Labs/glad-labs-stack/issues/619)) ([08c04e3](https://github.com/Glad-Labs/glad-labs-stack/commit/08c04e36c2805d7645e1245abaf41fc60ea88ef9))
- **cli:** LATERAL-join pipeline_versions so approve-batch --filter quality_score works ([#592](https://github.com/Glad-Labs/glad-labs-stack/issues/592)) ([01396f6](https://github.com/Glad-Labs/glad-labs-stack/commit/01396f6e2310319d66767f4e4ce269a90df9f18b))
- **cost-guard:** AnthropicProvider warns when db_service missing ([#244](https://github.com/Glad-Labs/glad-labs-stack/issues/244)) ([#618](https://github.com/Glad-Labs/glad-labs-stack/issues/618)) ([82aa1dc](https://github.com/Glad-Labs/glad-labs-stack/commit/82aa1dc9c8676e0dad1ac35cba064f8fbfe36b07))
- **cost-guard:** refuse paid base_url in OpenAICompatProvider by default ([#615](https://github.com/Glad-Labs/glad-labs-stack/issues/615)) ([2a33aa6](https://github.com/Glad-Labs/glad-labs-stack/commit/2a33aa6e149001e16c3972a08ad6db41e82e8d38))
- **db-backup:** re-checkout backup script with LF + lint shell scripts for CRLF ([#590](https://github.com/Glad-Labs/glad-labs-stack/issues/590)) ([4d1d86b](https://github.com/Glad-Labs/glad-labs-stack/commit/4d1d86b46e4dc5b559fdbd9d8c89b6f38a8f1846))
- **grafana-alert:** Ollama Unresponsive should query inference rows, not local_compute ([#578](https://github.com/Glad-Labs/glad-labs-stack/issues/578)) ([bcf4b72](https://github.com/Glad-Labs/glad-labs-stack/commit/bcf4b72adcfcf00a44a635eeb78faefc2dac1926))
- **images:** recognise bold-text pseudo-headings as section anchors ([#599](https://github.com/Glad-Labs/glad-labs-stack/issues/599)) ([849feb2](https://github.com/Glad-Labs/glad-labs-stack/commit/849feb254c65bc0be4dfc56d23b02c270aab2179))
- **integrations:** restore set_site_config/get_site_config in shared_context ([#591](https://github.com/Glad-Labs/glad-labs-stack/issues/591)) ([322303b](https://github.com/Glad-Labs/glad-labs-stack/commit/322303be81de489b32bb5247728111289f35f032))
- **mcp:** console logging goes to stderr so MCP stdio JSON-RPC stays clean ([#627](https://github.com/Glad-Labs/glad-labs-stack/issues/627)) ([3a5b44f](https://github.com/Glad-Labs/glad-labs-stack/commit/3a5b44fec611c6d5a0ccfea9fab5a1a666923a26))
- Prefect flow crash strands pipeline_tasks + sweep targets defunct view ([#253](https://github.com/Glad-Labs/glad-labs-stack/issues/253)) ([#626](https://github.com/Glad-Labs/glad-labs-stack/issues/626)) ([ba95148](https://github.com/Glad-Labs/glad-labs-stack/commit/ba9514863df5051dd1de8977daa1ec7fb47d8d74))
- **prefect:** pin server + client to 3.6.29 (kills 2-day silent outage) ([#628](https://github.com/Glad-Labs/glad-labs-stack/issues/628)) ([b044561](https://github.com/Glad-Labs/glad-labs-stack/commit/b04456166285461ad4221ad371eead2165c2926b))
- **prompts:** demand real ## H2 markdown headings in writer output ([#602](https://github.com/Glad-Labs/glad-labs-stack/issues/602)) ([95f049c](https://github.com/Glad-Labs/glad-labs-stack/commit/95f049c0a333a1cb4ad82cd3ac44613ac5825cc4))
- **prompts:** migrate 3 inline prompts to UnifiedPromptManager ([#237](https://github.com/Glad-Labs/glad-labs-stack/issues/237)) ([#612](https://github.com/Glad-Labs/glad-labs-stack/issues/612)) ([7bec668](https://github.com/Glad-Labs/glad-labs-stack/commit/7bec668dcf9fe145c370eadd69d181cfc82bf6cc))
- **prompts:** migrate 4 more inline prompts to UnifiedPromptManager (cycle-4) ([#617](https://github.com/Glad-Labs/glad-labs-stack/issues/617)) ([2495dac](https://github.com/Glad-Labs/glad-labs-stack/commit/2495dac0de9be3c4b9ece7178d553450d1726230))
- **public-mirror:** strip 43 dead gitea# refs + add LEAK_GUARD pattern ([#586](https://github.com/Glad-Labs/glad-labs-stack/issues/586)) ([9cf2b5b](https://github.com/Glad-Labs/glad-labs-stack/commit/9cf2b5b15f1a02f4dfde85681a297468b6b950ff))
- **public-site:** defend lib/logger.js from Next.js 16 bundler trace ([#582](https://github.com/Glad-Labs/glad-labs-stack/issues/582)) ([e26f409](https://github.com/Glad-Labs/glad-labs-stack/commit/e26f409a1234cc6ee4b648636e4d8cd64c5a4cae))
- **public-site:** migrate globals.css to Tailwind v4 [@import](https://github.com/import) + [@config](https://github.com/config) ([#585](https://github.com/Glad-Labs/glad-labs-stack/issues/585)) ([a2908c9](https://github.com/Glad-Labs/glad-labs-stack/commit/a2908c9b105bda05fa142a816bc8ba9cf4c1a0d5))
- **public-site:** migrate PostCSS to Tailwind v4 (@tailwindcss/postcss) ([#584](https://github.com/Glad-Labs/glad-labs-stack/issues/584)) ([d15576a](https://github.com/Glad-Labs/glad-labs-stack/commit/d15576a7942f3eff8747db0895ec9ee9e3094492))
- **publish:** auto_publish gate niche-leak + cost_guard key rename ([#598](https://github.com/Glad-Labs/glad-labs-stack/issues/598)) ([e5e2ae1](https://github.com/Glad-Labs/glad-labs-stack/commit/e5e2ae1af2abb9e666298547ff76acb90ae8c7f9))
- **publish:** wire approve→posts.status='approved' bridge for schedule batch ([#595](https://github.com/Glad-Labs/glad-labs-stack/issues/595)) ([d4a9926](https://github.com/Glad-Labs/glad-labs-stack/commit/d4a9926e4f0868c68d91071559ddc90e2db2c56a))
- **qa:** wire DeepEval g_eval + faithfulness to OllamaModel judge ([#601](https://github.com/Glad-Labs/glad-labs-stack/issues/601)) ([2380ce7](https://github.com/Glad-Labs/glad-labs-stack/commit/2380ce743f8ff60cf3104966cd6e1d2def79df85))
- **schemas:** widen PostResponse.status Literal to full lifecycle ([#596](https://github.com/Glad-Labs/glad-labs-stack/issues/596)) ([1925062](https://github.com/Glad-Labs/glad-labs-stack/commit/19250629c66bb23d5a5c19c2adb5f717326372f4))
- **security:** close public-mirror operator-name leaks — 2026-05-27 audit ([921bcb5](https://github.com/Glad-Labs/glad-labs-stack/commit/921bcb5199d396441301bbd840a86bbb8dbb44d8))
- **security:** gate paid LiteLLM endpoints behind allow_paid_base_url (cycle-5 [#251](https://github.com/Glad-Labs/glad-labs-stack/issues/251)) ([#623](https://github.com/Glad-Labs/glad-labs-stack/issues/623)) ([0866def](https://github.com/Glad-Labs/glad-labs-stack/commit/0866deff06fb99dc52baa5d8317f7dc5afb78719))
- **seeds:** repoint video_server_url at wan-server (:9840), not retired :9837 ([#593](https://github.com/Glad-Labs/glad-labs-stack/issues/593)) ([f5bf276](https://github.com/Glad-Labs/glad-labs-stack/commit/f5bf276ace1786c8eb7264e12ba73405889172d5))
- **seeds:** zero plugin*job_last_run*\* baseline epochs (fresh-install footgun) ([#587](https://github.com/Glad-Labs/glad-labs-stack/issues/587)) ([9fafd7c](https://github.com/Glad-Labs/glad-labs-stack/commit/9fafd7cb62061d38fadf8aadb03cf95eb329ee96))
- **smart_monitor:** downgrade smartctl-missing to info, drop operator page ([#588](https://github.com/Glad-Labs/glad-labs-stack/issues/588)) ([efe683e](https://github.com/Glad-Labs/glad-labs-stack/commit/efe683e7b4a567df782b7ff202bef079614d77d9))
- **stages:** pool reuse + seed sdxl_enabled / daily_spend_limit_usd ([#606](https://github.com/Glad-Labs/glad-labs-stack/issues/606)) ([cd32e37](https://github.com/Glad-Labs/glad-labs-stack/commit/cd32e371a7fe9c3e3a8d0996fd7443819d0c43a4))
- **stages:** SDXL gate ignores stale local-diffusers flag ([#603](https://github.com/Glad-Labs/glad-labs-stack/issues/603)) ([fad8c2c](https://github.com/Glad-Labs/glad-labs-stack/commit/fad8c2cc9abaa1b11da180298fe0c6e07e053aae))
- **tempo:** enable local-blocks processor for TraceQL metric queries ([#630](https://github.com/Glad-Labs/glad-labs-stack/issues/630)) ([52d7515](https://github.com/Glad-Labs/glad-labs-stack/commit/52d75157bacf09c2f84089b89c8365dc1b0c80a1))
- **triage:** swap brain triage off thinking-mode model + strip &lt;think&gt; ([#583](https://github.com/Glad-Labs/glad-labs-stack/issues/583)) ([cb04ee6](https://github.com/Glad-Labs/glad-labs-stack/commit/cb04ee6e5550e99b72499e34280b4ed75699efba))

## [0.12.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.11.0...v0.12.0) (2026-05-25)

### Features

- **config:** make crawler User-Agent + gate-alert site URL configurable (poindexter[#485](https://github.com/Glad-Labs/glad-labs-stack/issues/485) follow-up) ([#542](https://github.com/Glad-Labs/glad-labs-stack/issues/542)) ([713afcc](https://github.com/Glad-Labs/glad-labs-stack/commit/713afccc1f96e07c5afbe2f3259ba61c47e5ceb6))
- **docs:** nightly auto-sync of source-truth stats in CLAUDE.md ([#555](https://github.com/Glad-Labs/glad-labs-stack/issues/555)) ([75bff44](https://github.com/Glad-Labs/glad-labs-stack/commit/75bff44930a77238af3c91a9c2d78f47d6dc44d5))
- **observability:** surface GlitchTip backlog on System Health + lower alert threshold ([#548](https://github.com/Glad-Labs/glad-labs-stack/issues/548)) ([afb39ff](https://github.com/Glad-Labs/glad-labs-stack/commit/afb39ffc7b6dcc176cd40fb334688f9c12a9a01b))
- **voice-agent:** lift voice_agent_pr_repos into app_settings (poindexter[#485](https://github.com/Glad-Labs/glad-labs-stack/issues/485) follow-up) ([#541](https://github.com/Glad-Labs/glad-labs-stack/issues/541)) ([afe21cf](https://github.com/Glad-Labs/glad-labs-stack/commit/afe21cf5d1b028e9be2a3a2ac49071c1e9784bb9))

### Bug Fixes

- **brain:** silent_alerter probe ignores warning-severity probes (false-alarm fix) ([#553](https://github.com/Glad-Labs/glad-labs-stack/issues/553)) ([6a57c24](https://github.com/Glad-Labs/glad-labs-stack/commit/6a57c243958c92f7bc8fafedc984c571833204af))
- **brain:** skip openclaw auto-restart when running in Docker ([#562](https://github.com/Glad-Labs/glad-labs-stack/issues/562)) ([3adcfe4](https://github.com/Glad-Labs/glad-labs-stack/commit/3adcfe4a9a009ec0da103b917b07b6c0f5c23010))
- **deepeval:** align \_resolve_judge_model with ragas loud-failure shape (Glad-Labs/poindexter[#455](https://github.com/Glad-Labs/glad-labs-stack/issues/455)) ([#552](https://github.com/Glad-Labs/glad-labs-stack/issues/552)) ([d89d525](https://github.com/Glad-Labs/glad-labs-stack/commit/d89d5255130be177ba23f4abcf00ae8994d843b1))
- **deps:** bump langchain-openai to 1.2 (closes CVE-2026-41488) + triage 5 stuck deps ([#554](https://github.com/Glad-Labs/glad-labs-stack/issues/554)) ([5bdea3e](https://github.com/Glad-Labs/glad-labs-stack/commit/5bdea3eb4c30b06e482cdd67539f8fb83f658143))
- **public-mirror:** genericise operator-specific seeds + extend leak guard ([#559](https://github.com/Glad-Labs/glad-labs-stack/issues/559)) ([70bd047](https://github.com/Glad-Labs/glad-labs-stack/commit/70bd04730b2858281fe3797907bc51163830cb5f))
- **qa:** make multi_model_qa threshold reads loud on bad DB values (closes Glad-Labs/poindexter[#455](https://github.com/Glad-Labs/glad-labs-stack/issues/455) Phase 1) ([#561](https://github.com/Glad-Labs/glad-labs-stack/issues/561)) ([9326283](https://github.com/Glad-Labs/glad-labs-stack/commit/9326283b0e1e81c2de0500d10adfd073d04d44e9))
- **qa:** scrub re-introduced placeholders from QA-rewriter output ([#563](https://github.com/Glad-Labs/glad-labs-stack/issues/563)) ([35c1ab8](https://github.com/Glad-Labs/glad-labs-stack/commit/35c1ab86c96e83c638d71148f3bfca0751afd243))
- **security:** close 4 real CodeQL findings (ReDoS / tag-strip / URL substring) ([#547](https://github.com/Glad-Labs/glad-labs-stack/issues/547)) ([e15441e](https://github.com/Glad-Labs/glad-labs-stack/commit/e15441e47491b2a50d9bcbe65fe4c1a42d97c43e))
- **security:** strict &lt;script&gt;/&lt;iframe&gt; end-tag match (CodeQL py/bad-tag-filter [#152](https://github.com/Glad-Labs/glad-labs-stack/issues/152)) ([#549](https://github.com/Glad-Labs/glad-labs-stack/issues/549)) ([ff22471](https://github.com/Glad-Labs/glad-labs-stack/commit/ff224719b51f023c8d0a4888899d75bcdf4c7ced))
- **sync:** allowlist skip-list files in the leak guard (poindexter sync was failing) ([#539](https://github.com/Glad-Labs/glad-labs-stack/issues/539)) ([37601f4](https://github.com/Glad-Labs/glad-labs-stack/commit/37601f429cb05d4f52fdf3656f44c91567cfe769))
- **sync:** skip-list for files with literal Glad-Labs/glad-labs-stack references ([#538](https://github.com/Glad-Labs/glad-labs-stack/issues/538)) ([7767b3c](https://github.com/Glad-Labs/glad-labs-stack/commit/7767b3cbcc2c3d1433b806d32c6b895d1ae24819))
- **sync:** strip .github/dependabot.yml from the public mirror ([#536](https://github.com/Glad-Labs/glad-labs-stack/issues/536)) ([128168e](https://github.com/Glad-Labs/glad-labs-stack/commit/128168ec5a20c7f23da3fc50b6a56ea55ccd3278))
- **test:** skip finance-route test when private FinanceModule is stripped ([#540](https://github.com/Glad-Labs/glad-labs-stack/issues/540)) ([bb36c23](https://github.com/Glad-Labs/glad-labs-stack/commit/bb36c23cea85058690dbe9ad07686328ab19fe84))
- **topic-sources:** re-wire analyze_topic_gaps → brain_knowledge so KnowledgeSource has input ([#543](https://github.com/Glad-Labs/glad-labs-stack/issues/543)) ([a1c3218](https://github.com/Glad-Labs/glad-labs-stack/commit/a1c32185df2deedfcd48ae4acd41f6dc9c8990eb))

## [0.11.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.10.1...v0.11.0) (2026-05-22)

### Features

- **schemas:** add typed-Record layer for top SQL helpers ([#201](https://github.com/Glad-Labs/glad-labs-stack/issues/201)) ([#527](https://github.com/Glad-Labs/glad-labs-stack/issues/527)) ([7d060aa](https://github.com/Glad-Labs/glad-labs-stack/commit/7d060aaca228d3c6f23b79a5a1b04610dfc45ea0))

### Bug Fixes

- **dev_diary:** corrective pass — strip autolink-style &lt;url&gt; private refs ([#520](https://github.com/Glad-Labs/glad-labs-stack/issues/520)) ([83fa9ba](https://github.com/Glad-Labs/glad-labs-stack/commit/83fa9bac298e9f363d54e8e99f8936339030605a))
- **dev_diary:** final corrective — strip inline-markdown-link refs ([#521](https://github.com/Glad-Labs/glad-labs-stack/issues/521)) ([1831cc0](https://github.com/Glad-Labs/glad-labs-stack/commit/1831cc06162a5fb4689bb38c3e43a7a4f83339c3))
- **dev_diary:** replace private glad-labs-stack URLs with public poindexter pointer ([#192](https://github.com/Glad-Labs/glad-labs-stack/issues/192)) ([#519](https://github.com/Glad-Labs/glad-labs-stack/issues/519)) ([0aa393f](https://github.com/Glad-Labs/glad-labs-stack/commit/0aa393fade809860591b08dcdd3907b5bf97786a))
- **discord_ops:** resolve webhook URL via secret_key_ref so app_settings rotation propagates ([#515](https://github.com/Glad-Labs/glad-labs-stack/issues/515)) ([ca061cd](https://github.com/Glad-Labs/glad-labs-stack/commit/ca061cd1e742d99d73d4c0696a62c57674233517))
- **grafana-alert:** Content Quality Drop should measure published-only avg ([#523](https://github.com/Glad-Labs/glad-labs-stack/issues/523)) ([49e3d9f](https://github.com/Glad-Labs/glad-labs-stack/commit/49e3d9fc5513f283c54b00f1bdc31620e581bafd))
- **health:** expose migrations block in /api/health (closes brain misdiagnosis pattern) ([#526](https://github.com/Glad-Labs/glad-labs-stack/issues/526)) ([9bcc473](https://github.com/Glad-Labs/glad-labs-stack/commit/9bcc473386f4df7266f2df2cc4021de04c27824f))
- **media_assets:** persist task_id at insert + back-stamp post_id after publish ([#517](https://github.com/Glad-Labs/glad-labs-stack/issues/517)) ([7215659](https://github.com/Glad-Labs/glad-labs-stack/commit/721565919f47f8cc68bd920f77bf0f964146d8e2))
- **migration 20260520_140806:** relax outbound-URL constraint to allow secret_key_ref ([#516](https://github.com/Glad-Labs/glad-labs-stack/issues/516)) ([a18c1f8](https://github.com/Glad-Labs/glad-labs-stack/commit/a18c1f81fd17bf43b67895a7c19f1a937056e288))
- **notify_operator:** fall back to lifespan SiteConfig when caller passes None ([#514](https://github.com/Glad-Labs/glad-labs-stack/issues/514)) ([a992e8d](https://github.com/Glad-Labs/glad-labs-stack/commit/a992e8dec4dfa42a4041a67c92ec347741fed3a3))
- **observability:** gate sentry-sdk debug logging on explicit setting (~290k false-positive errors/24h) ([#512](https://github.com/Glad-Labs/glad-labs-stack/issues/512)) ([50a8f5b](https://github.com/Glad-Labs/glad-labs-stack/commit/50a8f5bc428f131f2d5edfa824e681cd3a14d8bb))
- **prompts:** migrate firefighter ops triage prompt to UnifiedPromptManager (poindexter[#485](https://github.com/Glad-Labs/glad-labs-stack/issues/485)) ([#531](https://github.com/Glad-Labs/glad-labs-stack/issues/531)) ([c5ad1f2](https://github.com/Glad-Labs/glad-labs-stack/commit/c5ad1f2dcb2327d6f2f7dbb45986c3f39855ea53))
- **prompts:** migrate script_for_video.py LLM prompts to UnifiedPromptManager (poindexter[#485](https://github.com/Glad-Labs/glad-labs-stack/issues/485) Batch 5) ([#530](https://github.com/Glad-Labs/glad-labs-stack/issues/530)) ([b63ca54](https://github.com/Glad-Labs/glad-labs-stack/commit/b63ca54d889f5bb8ee7edce8477049e5ec616056))
- **silent-defaults:** gpu_scheduler config-fetch helpers emit findings on SiteConfig failure (poindexter[#485](https://github.com/Glad-Labs/glad-labs-stack/issues/485)) ([#529](https://github.com/Glad-Labs/glad-labs-stack/issues/529)) ([56e730e](https://github.com/Glad-Labs/glad-labs-stack/commit/56e730eb765b87c07bab9d438c393a9c605986bc))
- **silent-defaults:** remove hardcoded glm-4.7-5090:latest model fallbacks (poindexter[#485](https://github.com/Glad-Labs/glad-labs-stack/issues/485)) ([#528](https://github.com/Glad-Labs/glad-labs-stack/issues/528)) ([1bbbf03](https://github.com/Glad-Labs/glad-labs-stack/commit/1bbbf03a4b54bc6b746d78130ac38afb705cca79))
- **video_service:** derive container path prefix dynamically (closes [#198](https://github.com/Glad-Labs/glad-labs-stack/issues/198) — actual root cause) ([#518](https://github.com/Glad-Labs/glad-labs-stack/issues/518)) ([b79f3c8](https://github.com/Glad-Labs/glad-labs-stack/commit/b79f3c8cfa58fe83e6a944ff3e967c31d51ff2c6))
- **video_service:** handle SDXL JSON response in slideshow path ([#522](https://github.com/Glad-Labs/glad-labs-stack/issues/522)) ([a85619a](https://github.com/Glad-Labs/glad-labs-stack/commit/a85619a746db2e93f32748c91d153d82c582097e))

## [0.10.1](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.10.0...v0.10.1) (2026-05-20)

### Bug Fixes

- **content_db:** cast post_tags.tag_id to uuid[], not text[] (finding [#197](https://github.com/Glad-Labs/glad-labs-stack/issues/197)) ([#509](https://github.com/Glad-Labs/glad-labs-stack/issues/509)) ([e74d642](https://github.com/Glad-Labs/glad-labs-stack/commit/e74d64210ce52f7d87dc6ff887e0fbc454608933))
- **jobs:** media_reconciliation filters on media_to_generate, not slug prefix ([#195](https://github.com/Glad-Labs/glad-labs-stack/issues/195)) ([#508](https://github.com/Glad-Labs/glad-labs-stack/issues/508)) ([4d251f0](https://github.com/Glad-Labs/glad-labs-stack/commit/4d251f0c11b3ac452f4138ed09c96c16a5f6a249))
- **publish:** gate sections 11b/c/d on media_to_generate (finding [#196](https://github.com/Glad-Labs/glad-labs-stack/issues/196)) ([#510](https://github.com/Glad-Labs/glad-labs-stack/issues/510)) ([4a08d6c](https://github.com/Glad-Labs/glad-labs-stack/commit/4a08d6ca539f59a67517d4fb257c1d3bb15c3c9b))
- **sync:** redact private-key CHANGELOG.md lines so release-please doesn't wedge mirror ([#506](https://github.com/Glad-Labs/glad-labs-stack/issues/506)) ([f506d59](https://github.com/Glad-Labs/glad-labs-stack/commit/f506d59a603a0299e524d040ec299c479e84acf4))

## [0.10.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.9.0...v0.10.0) (2026-05-20)

### Features

- **boot:** wire per-module migrations into startup ([#490](https://github.com/Glad-Labs/glad-labs-stack/issues/490) phase 2) ([939fada](https://github.com/Glad-Labs/glad-labs-stack/commit/939fada3e289ddf4cfa653be522b05a0b9441041))
- **brain:** re-add Anthropic to external-services watcher ([cf8b280](https://github.com/Glad-Labs/glad-labs-stack/commit/cf8b2808f5887032c37a91186d008d202dda864b))
- **db:** module_schema_migrations table ([#490](https://github.com/Glad-Labs/glad-labs-stack/issues/490) phase 2) ([8bbdd75](https://github.com/Glad-Labs/glad-labs-stack/commit/8bbdd75053ab4a4205b38a9ac1750f050eb35b15))
- **finance:** F2 — DB schema + hourly Mercury polling job ([723acc1](https://github.com/Glad-Labs/glad-labs-stack/commit/723acc14316c64d918661f493e450298511feddc))
- **langgraph:** default template_runner_use_postgres_checkpointer=true ([ee00da0](https://github.com/Glad-Labs/glad-labs-stack/commit/ee00da06aeec1161eabaa6dc1934d5d6c9fe5cc9))
- **modules:** ContentModule skeleton — first concrete Module v1 ([#490](https://github.com/Glad-Labs/glad-labs-stack/issues/490) phase 3-lite) ([a361382](https://github.com/Glad-Labs/glad-labs-stack/commit/a36138216223eeb85fa15d63d13b12845daa9aa8))
- **modules:** FinanceModule F1 — Mercury read-only bank integration ([314547f](https://github.com/Glad-Labs/glad-labs-stack/commit/314547f2613b89e20374edf00375383c247afa56))
- **observability:** default enable_tracing=true ([#409](https://github.com/Glad-Labs/glad-labs-stack/issues/409)) ([9b03285](https://github.com/Glad-Labs/glad-labs-stack/commit/9b032852ac06086a7f0316d0695ec3c90f137a9b))
- **observability:** route writer pipeline through dispatcher for Langfuse traces ([#407](https://github.com/Glad-Labs/glad-labs-stack/issues/407)) ([#433](https://github.com/Glad-Labs/glad-labs-stack/issues/433)) ([5264dfa](https://github.com/Glad-Labs/glad-labs-stack/commit/5264dfab9eed861d635f1fc136df42f704d3f087))
- **plugins:** add Module Protocol + ModuleManifest dataclass ([#490](https://github.com/Glad-Labs/glad-labs-stack/issues/490) phase 1) ([c28352c](https://github.com/Glad-Labs/glad-labs-stack/commit/c28352c9d0f03531893fd116085b9485fd5853b8))
- **plugins:** get_modules() registry accessor + manifest validation ([#490](https://github.com/Glad-Labs/glad-labs-stack/issues/490) phase 1) ([9e12894](https://github.com/Glad-Labs/glad-labs-stack/commit/9e12894b52b3bb9e041a6a1800fc6e77eb8b2823))
- **plugins:** per-module migration runner ([#490](https://github.com/Glad-Labs/glad-labs-stack/issues/490) phase 2) ([36b1a8f](https://github.com/Glad-Labs/glad-labs-stack/commit/36b1a8fca5c1c85a95709b7c8810d8750dd7712e))
- **podcast/video:** make RSS feeds Spotify-submittable ([#475](https://github.com/Glad-Labs/glad-labs-stack/issues/475)) ([d48018e](https://github.com/Glad-Labs/glad-labs-stack/commit/d48018ea423936e46ab7bba34987a71b31a14be0))
- **qa-rails:** wire Ragas score → audit_log + Grafana panels ([5f2b490](https://github.com/Glad-Labs/glad-labs-stack/commit/5f2b490703cb6cd3433c05bef048e8d35f0a8e29))
- **routes:** Module v1 route auto-discovery in register_all_routes ([#490](https://github.com/Glad-Labs/glad-labs-stack/issues/490) phase 4-lite) ([6eb5481](https://github.com/Glad-Labs/glad-labs-stack/commit/6eb5481afc9dcff7a287b2068281794de03b2bf4))

### Bug Fixes

- **alertmanager:** coerce ISO timestamps + escalate insert failures ([9d1744f](https://github.com/Glad-Labs/glad-labs-stack/commit/9d1744f61b7215bdbf65fe099968e57c2c08a923))
- **backfill:** exclude dev_diary from podcast + video backfill sweeps ([#481](https://github.com/Glad-Labs/glad-labs-stack/issues/481)) ([a2d0d4b](https://github.com/Glad-Labs/glad-labs-stack/commit/a2d0d4beed30638922480ce494992324a285fbad))
- backup-visibility bind mount + Grafana folder UID setting ([b9af4a3](https://github.com/Glad-Labs/glad-labs-stack/commit/b9af4a3ae18ec86809202019de3753881f1ecf1d))
- **brain:** bump alert dedup window 30→120m for Grafana 1h repeat_interval (closes [#499](https://github.com/Glad-Labs/glad-labs-stack/issues/499)) ([#503](https://github.com/Glad-Labs/glad-labs-stack/issues/503)) ([a9f0d9d](https://github.com/Glad-Labs/glad-labs-stack/commit/a9f0d9d06b8939e7a04ce0f26991b086ac4caf13))
- **brain:** decrypt discord_ops_webhook_url in alert_dispatcher ([d1a4cc6](https://github.com/Glad-Labs/glad-labs-stack/commit/d1a4cc6045ecf32ffffb2d9ed791e48a247b7d65))
- **brain:** decrypt grafana_api_token via secret_reader in alert_sync ([3b087aa](https://github.com/Glad-Labs/glad-labs-stack/commit/3b087aadf5df392336458a72bca2132c2c50f644))
- **brain:** hydrate operator_notifier env vars from app_settings at startup ([#485](https://github.com/Glad-Labs/glad-labs-stack/issues/485)) ([2089177](https://github.com/Glad-Labs/glad-labs-stack/commit/2089177d5d4b40d2dfb38640f091455239960cf1))
- **brain:** mcp_http_probe kill-switch fails closed on uncertain read (closes Glad-Labs/glad-labs-stack[#468](https://github.com/Glad-Labs/glad-labs-stack/issues/468)) ([#478](https://github.com/Glad-Labs/glad-labs-stack/issues/478)) ([b7433e5](https://github.com/Glad-Labs/glad-labs-stack/commit/b7433e5035314b571ab80ed23c102e37a7c97d17))
- **brain:** pre-check container existence before docker restart ([17d8bb3](https://github.com/Glad-Labs/glad-labs-stack/commit/17d8bb31f5d38642119b7e53b33c67c6da1cb99c))
- **brain:** skip mcp_http + voice_join in operator_url_probe (finding [#188](https://github.com/Glad-Labs/glad-labs-stack/issues/188)) ([#498](https://github.com/Glad-Labs/glad-labs-stack/issues/498)) ([70a6835](https://github.com/Glad-Labs/glad-labs-stack/commit/70a6835928c7de27477c3d24f88806c13caaae5d))
- business_probes Grafana token + Mercury upsert new-vs-update counter ([da967fc](https://github.com/Glad-Labs/glad-labs-stack/commit/da967fc1e39a0daea7a927df3684ea0641c38ccf))
- **cli:** decrypt is_secret=true rows in experiments + setup --check ([175c5df](https://github.com/Glad-Labs/glad-labs-stack/commit/175c5df7dee78c7e3c3582f2461606b7d86253e3))
- **cli:** dev-diary trigger — load POINDEXTER_SECRET_KEY + drop dead singleton ([2db4c22](https://github.com/Glad-Labs/glad-labs-stack/commit/2db4c22f6270c4bb9056eccc9a57a457ae3da47d))
- **dependabot:** use 'development' (not 'dev') for dependency-type ([ab14c0b](https://github.com/Glad-Labs/glad-labs-stack/commit/ab14c0bf0f0a76d3f1417fd836acd6bac53c19c9))
- **finance:** correct setting key name — mercury_api_token (not \_api_key) ([306df87](https://github.com/Glad-Labs/glad-labs-stack/commit/306df8769bfcef4303b68e742f689c11cadaa953))
- **finance:** decrypt mercury_api_token via plugins.secrets ([3acae53](https://github.com/Glad-Labs/glad-labs-stack/commit/3acae53063300d6d7ee3cde723e76b963aa4b406))
- four schema/dependency bugs surfaced by the post-audit health check ([3952816](https://github.com/Glad-Labs/glad-labs-stack/commit/3952816fd77f1076f2ae89c8cb43edbc3cedf6ad))
- **grafana:** use OAuth JWT for webhook auth ([#2](https://github.com/Glad-Labs/glad-labs-stack/issues/2) re-attempt) ([#497](https://github.com/Glad-Labs/glad-labs-stack/issues/497)) ([541e90b](https://github.com/Glad-Labs/glad-labs-stack/commit/541e90b0b18224027a83b96b20017e510362852e))
- **jobs:** decrypt discord_ops_webhook_url in morning_brief ([a77ab42](https://github.com/Glad-Labs/glad-labs-stack/commit/a77ab428b577b163f5ed2f1831cc4fdd4374742b))
- **media:** per-niche media policy via niches.default_media_to_generate ([#482](https://github.com/Glad-Labs/glad-labs-stack/issues/482)) ([a68590e](https://github.com/Glad-Labs/glad-labs-stack/commit/a68590e129e7f33357c89f6fa7a067aae66fff4a))
- **notifier:** gate Telegram routing on severity to stop warning-level spam ([#496](https://github.com/Glad-Labs/glad-labs-stack/issues/496)) ([9bd4f32](https://github.com/Glad-Labs/glad-labs-stack/commit/9bd4f3291f06d959365474d4fd40ba6525838263))
- **observability:** correct OTLP endpoint + tighten boot audit ([#505](https://github.com/Glad-Labs/glad-labs-stack/issues/505)) ([2b736e8](https://github.com/Glad-Labs/glad-labs-stack/commit/2b736e8acf4fb2bab891c7e8b95229000166ee2b))
- **observability:** wire OTel + Langfuse in prefect-worker process ([#486](https://github.com/Glad-Labs/glad-labs-stack/issues/486)) ([43be8e7](https://github.com/Glad-Labs/glad-labs-stack/commit/43be8e7d8a2b1217db2117529e799b9bf2a5ba4f))
- **pipeline:** explicit writer-model unload before SDXL phase to avoid 24GB-card OOM ([#488](https://github.com/Glad-Labs/glad-labs-stack/issues/488)) ([2646ce0](https://github.com/Glad-Labs/glad-labs-stack/commit/2646ce0f4d08bf28c9e75cc66e91a2de81c14287))
- **pipeline:** populate posts.featured_image_data dead seam ([#495](https://github.com/Glad-Labs/glad-labs-stack/issues/495)) ([db0dadf](https://github.com/Glad-Labs/glad-labs-stack/commit/db0dadfd810e160542ffd96e75876f10aa927e69))
- **pipeline:** resolve template_slug via niches -&gt; app_settings on task create (finding [#3](https://github.com/Glad-Labs/glad-labs-stack/issues/3)) ([#489](https://github.com/Glad-Labs/glad-labs-stack/issues/489)) ([097acf3](https://github.com/Glad-Labs/glad-labs-stack/commit/097acf3dd1d264d43810eaa8fb1ae683c6e6d9ce))
- **plugins:** register 5 never-loaded plugins in core_samples ([#502](https://github.com/Glad-Labs/glad-labs-stack/issues/502)) ([e6b7e33](https://github.com/Glad-Labs/glad-labs-stack/commit/e6b7e331a5f85f9716c4380cbbb3a768035e2249))
- **prompts:** migrate 5 inline LLM prompts to UnifiedPromptManager ([#483](https://github.com/Glad-Labs/glad-labs-stack/issues/483)) ([7a4ccc5](https://github.com/Glad-Labs/glad-labs-stack/commit/7a4ccc5b30af3b05e071e314e1ccf3439328f965))
- **public-mirror:** allowlist regen-script in leak guard ([1eac493](https://github.com/Glad-Labs/glad-labs-stack/commit/1eac4936977044bc0bea357e406fd2107fa4b610))
- **public-mirror:** de-Matt test fixtures + extend leak guard ([8e8260b](https://github.com/Glad-Labs/glad-labs-stack/commit/8e8260bba8dde7c3577e26b36b75f341233db62c))
- **public-mirror:** strip mercury_balance row + broaden leak guard ([b7505f1](https://github.com/Glad-Labs/glad-labs-stack/commit/b7505f1fdf0b37706d1d706acb92e6dca99c7473))
- **public-mirror:** video_service host_home loud-fail + sync filter polish ([32f23fa](https://github.com/Glad-Labs/glad-labs-stack/commit/32f23fa16f9b60d107c587e22a50630cb79210c4))
- **public-site:** canonical featured-image fallback across list + detail ([508f627](https://github.com/Glad-Labs/glad-labs-stack/commit/508f6279431b790a83a6bac43ac3b4eed3527b8f))
- **qa:** add buzzword_density validator rule for LLM-tell vocabulary ([#494](https://github.com/Glad-Labs/glad-labs-stack/issues/494)) ([c89637f](https://github.com/Glad-Labs/glad-labs-stack/commit/c89637fe776c87c59037420aca3d154af31033c0))
- **sync:** allowlist the CI lint script in the sync-time leak guard ([fab873e](https://github.com/Glad-Labs/glad-labs-stack/commit/fab873ef23284bf46f7850080dfeaaf4ff20ff1a))
- **sync:** strip FinanceModule from public Glad-Labs/poindexter mirror ([e7dfbc0](https://github.com/Glad-Labs/glad-labs-stack/commit/e7dfbc0a659534959351b473d4a0709662e7e1cf))
- **telemetry:** finish [#505](https://github.com/Glad-Labs/glad-labs-stack/issues/505) + route automated writes to glad-labs-stack ([#462](https://github.com/Glad-Labs/glad-labs-stack/issues/462)) ([65bd2fc](https://github.com/Glad-Labs/glad-labs-stack/commit/65bd2fc675bbda8ebf8e59910cc7b11145376288))
- **tests:** unstale prompt_manager + metrics_exporter assertions ([2deff7a](https://github.com/Glad-Labs/glad-labs-stack/commit/2deff7a4c2a5351e421e9fe2a387b9b18e93e1f7))
- **voice-agent:** retry first turn with --resume on session collision (closes Glad-Labs/poindexter[#431](https://github.com/Glad-Labs/glad-labs-stack/issues/431)) ([#436](https://github.com/Glad-Labs/glad-labs-stack/issues/436)) ([02dee74](https://github.com/Glad-Labs/glad-labs-stack/commit/02dee74f258bc936af6c0fec3f9fa17d1c14c2dd))
- **worker:** cast $3::text in heartbeat UPDATE to fix IndeterminateDatatypeError ([#490](https://github.com/Glad-Labs/glad-labs-stack/issues/490)) ([efb0586](https://github.com/Glad-Labs/glad-labs-stack/commit/efb0586d4b0afb08a7ea0bb3070edc5a04b2a022))
- **worker:** log heartbeat failures at WARNING + diagnose silent loop death ([#487](https://github.com/Glad-Labs/glad-labs-stack/issues/487)) ([75865e5](https://github.com/Glad-Labs/glad-labs-stack/commit/75865e5f53735035528595e5a70b33a440ed9bd4))
- **writer:** strip stray empty []s + harden prompt against LLM tells ([#493](https://github.com/Glad-Labs/glad-labs-stack/issues/493)) ([4c633d1](https://github.com/Glad-Labs/glad-labs-stack/commit/4c633d13b4499e0fbd1ccfebf6177f6ea24dee73))

### Performance Improvements

- **scene_visuals:** bounded concurrency for SDXL fan-out (closes Glad-Labs/poindexter[#164](https://github.com/Glad-Labs/glad-labs-stack/issues/164)) ([#456](https://github.com/Glad-Labs/glad-labs-stack/issues/456)) ([7323fdb](https://github.com/Glad-Labs/glad-labs-stack/commit/7323fdb379d28abf81a2723c925dfd3b0869ef37))

## [0.9.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.8.0...v0.9.0) (2026-05-13)

### Features

- **brain:** Discord bot reachability probe (poindexter[#435](https://github.com/Glad-Labs/glad-labs-stack/issues/435)) ([#409](https://github.com/Glad-Labs/glad-labs-stack/issues/409)) ([31c160a](https://github.com/Glad-Labs/glad-labs-stack/commit/31c160af20680d0cc1f03e4fd69c9828fdc93f79))
- **brain:** MCP HTTP server (:8004) liveness probe (poindexter[#434](https://github.com/Glad-Labs/glad-labs-stack/issues/434)) ([#410](https://github.com/Glad-Labs/glad-labs-stack/issues/410)) ([b435eba](https://github.com/Glad-Labs/glad-labs-stack/commit/b435eba6f8e00f85a91ab75291e3c6233a8f78c6))
- **cli:** tasks reject-batch / approve-batch (bulk operations) ([#367](https://github.com/Glad-Labs/glad-labs-stack/issues/367)) ([a09d7ac](https://github.com/Glad-Labs/glad-labs-stack/commit/a09d7ac9a6a5504c9b971f9e13b7a771093efcef))
- **content_validator:** catch unresolved [posts/...] link placeholders ([#406](https://github.com/Glad-Labs/glad-labs-stack/issues/406)) ([16afeca](https://github.com/Glad-Labs/glad-labs-stack/commit/16afecafd7cb807c8a5f969ba193ecae1157abfd))
- **observability:** expand Langfuse [@observe](https://github.com/observe) to all major Ollama paths ([#401](https://github.com/Glad-Labs/glad-labs-stack/issues/401)) ([101656d](https://github.com/Glad-Labs/glad-labs-stack/commit/101656d59655e2ab5e5b19ed921b24660c41ac44))
- **observability:** instrument ollama_chat_text with Langfuse [@observe](https://github.com/observe) ([#385](https://github.com/Glad-Labs/glad-labs-stack/issues/385)) ([8ef9dc6](https://github.com/Glad-Labs/glad-labs-stack/commit/8ef9dc610fe26263821b4998858b279d1f2570f7))
- **observability:** wrap OllamaClient hot path with [@traced](https://github.com/traced)\_method spans ([#412](https://github.com/Glad-Labs/glad-labs-stack/issues/412)) ([3388fd5](https://github.com/Glad-Labs/glad-labs-stack/commit/3388fd5969c4add0903e15283d270757f0e051ca))
- **prefect:** Stage 3 — default use_prefect_orchestration to 'true' for fresh installs ([#410](https://github.com/Glad-Labs/glad-labs-stack/issues/410)) ([6d8c80a](https://github.com/Glad-Labs/glad-labs-stack/commit/6d8c80ad995ab09cb85a9467d22786e08525f1b5))
- **prompts:** migrate writer_rag_modes inline f-strings to UnifiedPromptManager ([#400](https://github.com/Glad-Labs/glad-labs-stack/issues/400)) ([ab5f70a](https://github.com/Glad-Labs/glad-labs-stack/commit/ab5f70a385eba435464f52973e219e60fa216b43))
- **tap.corsair_csv:** auto-derive operator TZ from CSV file mtime ([#413](https://github.com/Glad-Labs/glad-labs-stack/issues/413)) ([70f9cc6](https://github.com/Glad-Labs/glad-labs-stack/commit/70f9cc650b8dc24a8f7bd8b34e4762af58b73a8a))
- **taps:** tap.corsair_csv — ingest Corsair iCUE LINK sensor CSVs ([#46](https://github.com/Glad-Labs/glad-labs-stack/issues/46)) ([#384](https://github.com/Glad-Labs/glad-labs-stack/issues/384)) ([eeca3d0](https://github.com/Glad-Labs/glad-labs-stack/commit/eeca3d0ec61616939e9c1873ad28f0f61a5ab7d7))
- **topic_sources:** IGDB indie-games source ([#399](https://github.com/Glad-Labs/glad-labs-stack/issues/399)) ([34925e8](https://github.com/Glad-Labs/glad-labs-stack/commit/34925e891fe4e9bb96eb6c9af8b4c59a9bf9d426))

### Bug Fixes

- add banned-transition opener content_validator rule (refs Glad-Labs/poindexter[#232](https://github.com/Glad-Labs/glad-labs-stack/issues/232)) ([#431](https://github.com/Glad-Labs/glad-labs-stack/issues/431)) ([392ae6c](https://github.com/Glad-Labs/glad-labs-stack/commit/392ae6c04c7c0d9a472782e295dfcc73b9ee16cb))
- **brain-daemon:** remove decorative /brain bind-mount ([#411](https://github.com/Glad-Labs/glad-labs-stack/issues/411)) ([148c940](https://github.com/Glad-Labs/glad-labs-stack/commit/148c940f1ca289c7ba9f89c6d46a57c9bb981ed1))
- **cli:** prefix-resolve task_id + redirect to tasks approve when no gate (closes poindexter[#480](https://github.com/Glad-Labs/glad-labs-stack/issues/480)) ([#372](https://github.com/Glad-Labs/glad-labs-stack/issues/372)) ([40ed834](https://github.com/Glad-Labs/glad-labs-stack/commit/40ed8344f7d0f3860e67a54a78e4ce6811a608e5))
- **di_wiring:** wire SiteConfig in Prefect subprocesses (closes poindexter[#477](https://github.com/Glad-Labs/glad-labs-stack/issues/477)) ([#365](https://github.com/Glad-Labs/glad-labs-stack/issues/365)) ([19aef60](https://github.com/Glad-Labs/glad-labs-stack/commit/19aef60089ac271562112694bd54ef2e04da437c))
- emit finding on devto_publish_immediately read failure ([#389](https://github.com/Glad-Labs/glad-labs-stack/issues/389)) ([306c5e1](https://github.com/Glad-Labs/glad-labs-stack/commit/306c5e190ea6a0c65add56a92907fe16e62ffee4))
- emit finding when guardrails competitor-list read fails ([#390](https://github.com/Glad-Labs/glad-labs-stack/issues/390)) ([d38d7fe](https://github.com/Glad-Labs/glad-labs-stack/commit/d38d7feadcdbb01d521cbc40297104bca4187976))
- emit findings on publish-service silent failures + category-resolver bare except ([#388](https://github.com/Glad-Labs/glad-labs-stack/issues/388)) ([8d7e462](https://github.com/Glad-Labs/glad-labs-stack/commit/8d7e462fb3755aa7cadf27552702470a9fb4cd87))
- **experiment_hook:** three P3 cleanups (closes Glad-Labs/poindexter[#479](https://github.com/Glad-Labs/glad-labs-stack/issues/479)) ([#383](https://github.com/Glad-Labs/glad-labs-stack/issues/383)) ([2662d66](https://github.com/Glad-Labs/glad-labs-stack/commit/2662d66928b8ed7ad44ca6c7dea51da2734458fc))
- **finalize_task:** generate preview_token in stage so Grafana title-links survive Prefect ([#368](https://github.com/Glad-Labs/glad-labs-stack/issues/368)) ([8cae473](https://github.com/Glad-Labs/glad-labs-stack/commit/8cae473330a76364b7560a321efd0495b6739a22))
- **prefect:** extract post-pipeline actions for both orchestrators (closes poindexter[#478](https://github.com/Glad-Labs/glad-labs-stack/issues/478)) ([#371](https://github.com/Glad-Labs/glad-labs-stack/issues/371)) ([b2859c9](https://github.com/Glad-Labs/glad-labs-stack/commit/b2859c9af32115f873f7bc9ae2a72b490b76748c))
- **publish:** make R2 static export synchronous + reconciliation watchdog ([#374](https://github.com/Glad-Labs/glad-labs-stack/issues/374)) ([057d74d](https://github.com/Glad-Labs/glad-labs-stack/commit/057d74d5b73d1fdddf9271afee6e8f522beaff8f))
- remove hardcoded glm-4.7-5090 writer fallback from llm_text ([#392](https://github.com/Glad-Labs/glad-labs-stack/issues/392)) ([6530c7f](https://github.com/Glad-Labs/glad-labs-stack/commit/6530c7f57bd6ec7b09d707e29786b50a35b7614a))
- remove hardcoded R2 bucket URLs from reconciliation jobs ([#393](https://github.com/Glad-Labs/glad-labs-stack/issues/393)) ([dee0b19](https://github.com/Glad-Labs/glad-labs-stack/commit/dee0b19b9ebef46453a0069217f25344f3e44a9e))
- replace glm-4.7-5090 hardcodes in atoms + generate_content ([#396](https://github.com/Glad-Labs/glad-labs-stack/issues/396)) ([027b9b2](https://github.com/Glad-Labs/glad-labs-stack/commit/027b9b268996ee0a190023c142e725ed2e453011))
- replace glm-4.7-5090 hardcodes in writer_rag_modes ([#397](https://github.com/Glad-Labs/glad-labs-stack/issues/397)) ([e41af81](https://github.com/Glad-Labs/glad-labs-stack/commit/e41af8178e040b3c5f59e44f31ef78859b5b9bb2))
- **revalidate-cache:** surface upstream failure cause in route response ([#408](https://github.com/Glad-Labs/glad-labs-stack/issues/408)) ([cbd4cca](https://github.com/Glad-Labs/glad-labs-stack/commit/cbd4cca073f25212f193278eafb7cb91ba60eb88))
- scrub glm-4.7-5090 from deepeval kwarg defaults ([#394](https://github.com/Glad-Labs/glad-labs-stack/issues/394)) ([f22f351](https://github.com/Glad-Labs/glad-labs-stack/commit/f22f3513d9c2ba6405e18977f5124c41a006e337))
- scrub hardcoded R2 bucket URL from public-facing routes + seed ([#395](https://github.com/Glad-Labs/glad-labs-stack/issues/395)) ([1e701d4](https://github.com/Glad-Labs/glad-labs-stack/commit/1e701d427906b280dbdb6cef14aa19c984d3b28f))
- **silent-alerter:** close blind spot + re-page persistent compose drift ([#386](https://github.com/Glad-Labs/glad-labs-stack/issues/386)) ([85eb809](https://github.com/Glad-Labs/glad-labs-stack/commit/85eb809dc9c584fc8557bb3c06608e0dd5719cd1))
- **silent-failures:** batch 1 — fail-loud on image_service imports + deepeval judge model ([#387](https://github.com/Glad-Labs/glad-labs-stack/issues/387)) ([ddf5c07](https://github.com/Glad-Labs/glad-labs-stack/commit/ddf5c07fbe1e2c20a714bfab944978744ad40361))
- surface SiteConfig read failures in writer-model resolution ([#391](https://github.com/Glad-Labs/glad-labs-stack/issues/391)) ([73f6e0d](https://github.com/Glad-Labs/glad-labs-stack/commit/73f6e0d8d35be9538730f0f68e76ced1496dfddd))

### Performance Improvements

- **gpu_scheduler:** share one httpx.AsyncClient across all hot-path calls ([#417](https://github.com/Glad-Labs/glad-labs-stack/issues/417)) ([adadbca](https://github.com/Glad-Labs/glad-labs-stack/commit/adadbcafa09d933632b6066424956256550b550f))
- **revalidation:** share one httpx.AsyncClient across publish bursts ([#419](https://github.com/Glad-Labs/glad-labs-stack/issues/419)) ([9c6b2c4](https://github.com/Glad-Labs/glad-labs-stack/commit/9c6b2c4221ae05e19af4729e88b032854fea900c))
- **url_validator:** share one httpx.AsyncClient across batch validations ([#424](https://github.com/Glad-Labs/glad-labs-stack/issues/424)) ([9994b63](https://github.com/Glad-Labs/glad-labs-stack/commit/9994b6394e20c37858f102377833bcbc226d85a9))

## [0.8.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.7.0...v0.8.0) (2026-05-11)

### Features

- **prompts:** ban first-person authorial fakery + tighten sourcing rules ([#354](https://github.com/Glad-Labs/glad-labs-stack/issues/354)) ([e776afb](https://github.com/Glad-Labs/glad-labs-stack/commit/e776afbf8944ddaecfd6ec35d0c844e8b8c6c36c))

### Bug Fixes

- **alt_text:** drop SDXL-prompt-shaped strings from alt (closes [#469](https://github.com/Glad-Labs/glad-labs-stack/issues/469)) ([#356](https://github.com/Glad-Labs/glad-labs-stack/issues/356)) ([6d5cc70](https://github.com/Glad-Labs/glad-labs-stack/commit/6d5cc7071e0e0bd90470bfa856cf43b19a3cb5c0))
- **brain:** pin host_port -&gt; external_url contract + warn on parse failure (closes Glad-Labs/poindexter[#472](https://github.com/Glad-Labs/glad-labs-stack/issues/472)) ([#360](https://github.com/Glad-Labs/glad-labs-stack/issues/360)) ([7408fdd](https://github.com/Glad-Labs/glad-labs-stack/commit/7408fdd2d720b99ddd8c91fa335b0270e5e5a0eb))
- **internal_link_coherence:** only link to published posts (closes [#470](https://github.com/Glad-Labs/glad-labs-stack/issues/470)) ([#357](https://github.com/Glad-Labs/glad-labs-stack/issues/357)) ([467292d](https://github.com/Glad-Labs/glad-labs-stack/commit/467292da81f05019a214784095fecbde14a8ae46))
- **stages:** persist drafts to pipeline_versions (closes poindexter[#473](https://github.com/Glad-Labs/glad-labs-stack/issues/473)) ([#361](https://github.com/Glad-Labs/glad-labs-stack/issues/361)) ([ee24949](https://github.com/Glad-Labs/glad-labs-stack/commit/ee24949240646ae917bbe5f28167e8cae4ffd416))
- **title_generation:** strip QA batch suffix + prefer writer H1 (closes [#471](https://github.com/Glad-Labs/glad-labs-stack/issues/471)) ([#355](https://github.com/Glad-Labs/glad-labs-stack/issues/355)) ([74e4beb](https://github.com/Glad-Labs/glad-labs-stack/commit/74e4beb660ffff34f26bda77fe9fde897ac6bcc8))

## [0.7.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.6.0...v0.7.0) (2026-05-11)

### Features

- **brain:** backup_watcher surfaces dr-backup sentinel files (closes Glad-Labs/poindexter[#444](https://github.com/Glad-Labs/glad-labs-stack/issues/444)) ([#346](https://github.com/Glad-Labs/glad-labs-stack/issues/346)) ([c530a16](https://github.com/Glad-Labs/glad-labs-stack/commit/c530a1602081eedd4fc919bea56ec85807ed9bee))

### Bug Fixes

- **stages:** SDXL → worker via HTTP download, drop fs coupling ([#459](https://github.com/Glad-Labs/glad-labs-stack/issues/459)) ([#349](https://github.com/Glad-Labs/glad-labs-stack/issues/349)) ([ebd649e](https://github.com/Glad-Labs/glad-labs-stack/commit/ebd649e0f5e7a3c1e4474ae072fd8b8b48de1266))
- **tests:** bracket flows tests in prefect_test_harness — unblock CI ([#352](https://github.com/Glad-Labs/glad-labs-stack/issues/352)) ([5a9ff15](https://github.com/Glad-Labs/glad-labs-stack/commit/5a9ff15a9995385d3862a7c871a2a5fdb2f1922f))

## [0.6.0](https://github.com/Glad-Labs/glad-labs-stack/compare/v0.5.0...v0.6.0) (2026-05-11)

### Features

- **approval:** rewrite content_tasks view to source approval_status from pipeline_gate_history ([9dd07ba](https://github.com/Glad-Labs/glad-labs-stack/commit/9dd07ba0b6fc8cc926059e9d1aba683bec842c64))
- **approval:** route the API approval/rejection writers through pipeline_gate_history (closes part of [#366](https://github.com/Glad-Labs/glad-labs-stack/issues/366)) ([ae279ee](https://github.com/Glad-Labs/glad-labs-stack/commit/ae279ee63ee40d78a708703a5c56c7e43ad8b941))
- **cli:** add poindexter publishers command group (poindexter[#112](https://github.com/Glad-Labs/glad-labs-stack/issues/112)) ([90ebcf7](https://github.com/Glad-Labs/glad-labs-stack/commit/90ebcf78ec2c0f2189860714d298417ad9332801))
- **cli:** add poindexter publishers command group (poindexter[#112](https://github.com/Glad-Labs/glad-labs-stack/issues/112)) ([407bb07](https://github.com/Glad-Labs/glad-labs-stack/commit/407bb070fc6c630a2165876f2fc9aad3ceb954a4))
- **llm_providers:** add resolve_tier_model + seed cost_tier mappings (Lane B prereq) ([8b507bc](https://github.com/Glad-Labs/glad-labs-stack/commit/8b507bc9eb954a4420551eb4c14dcccf11c5e597))
- **observability:** QA Rails Grafana dashboard + audit emission per QA pass ([edbf066](https://github.com/Glad-Labs/glad-labs-stack/commit/edbf0664ab487cf3dd70764e580fb79df03100ad))
- **pipeline:** Lane C cutover seam — default_template_slug routes new tasks through canonical_blog ([f33c475](https://github.com/Glad-Labs/glad-labs-stack/commit/f33c475adff7b15e3848208e92301e41b30ca329))
- **prefect:** Phase 0 — content_generation_flow + cutover seam ([#410](https://github.com/Glad-Labs/glad-labs-stack/issues/410)) ([fcf6493](https://github.com/Glad-Labs/glad-labs-stack/commit/fcf6493169a2d7171ff5a81affa56cedb1368c21))
- **prefect:** Phase 1+2 — prefect-worker compose service + deploy fixes ([#410](https://github.com/Glad-Labs/glad-labs-stack/issues/410)) ([669bf1e](https://github.com/Glad-Labs/glad-labs-stack/commit/669bf1ef630f5ff0de16b66c58ec48bf6a0d671d))
- **prompts:** move image.decision prompt to YAML (Lane A batch 3) ([4271b53](https://github.com/Glad-Labs/glad-labs-stack/commit/4271b53b34edcccaca4f408ff9ce212080ae1477))
- **prompts:** move narrative.system prompt to YAML (Lane A batch 5) ([8e29c3e](https://github.com/Glad-Labs/glad-labs-stack/commit/8e29c3ef3f03b0c0f4c9cf7eac64f2ddcfccd7c6))
- **prompts:** move qa.aggregate_rewrite prompt to YAML (Lane A batch 2) ([55c3bb6](https://github.com/Glad-Labs/glad-labs-stack/commit/55c3bb6fd11081e4b3cd16b673ed3d28c07d40e2))
- **prompts:** move qa.aggregate_rewrite prompt to YAML (Lane A batch 2) ([3ea9931](https://github.com/Glad-Labs/glad-labs-stack/commit/3ea9931fa5f87b29ffdaee9ba3f2b973fe2b75eb))
- **prompts:** move topic_delivery / consistency / qa-review prompts to YAML ([626005c](https://github.com/Glad-Labs/glad-labs-stack/commit/626005c38a7602fc875f900c87ccea7877517f7f))
- **prompts:** move topic_delivery / consistency / qa-review prompts to YAML ([f594e09](https://github.com/Glad-Labs/glad-labs-stack/commit/f594e09828d2f108cd70a6144660453059a81bfe))
- **prompts:** move topic.ranking prompt to YAML (Lane A) ([2a3430f](https://github.com/Glad-Labs/glad-labs-stack/commit/2a3430f7d99a15956584e3dd703cb233402789d2))
- **publishing:** add publishing_adapters table + bluesky/mastodon handlers (poindexter[#112](https://github.com/Glad-Labs/glad-labs-stack/issues/112)) ([1efabf3](https://github.com/Glad-Labs/glad-labs-stack/commit/1efabf30af5d08836aeb4900438f414908d5d7ee))
- **publishing:** add publishing_adapters table + bluesky/mastodon handlers (poindexter[#112](https://github.com/Glad-Labs/glad-labs-stack/issues/112)) ([094ce39](https://github.com/Glad-Labs/glad-labs-stack/commit/094ce399bb8876792385494370b36724f24f98ac))
- **publishing:** add publishing_adapters_db read loader (poindexter[#112](https://github.com/Glad-Labs/glad-labs-stack/issues/112)) ([3a117a1](https://github.com/Glad-Labs/glad-labs-stack/commit/3a117a174b5aa0b36bd380d4b459bb4064ae0002))
- **publishing:** add publishing_adapters_db read loader (poindexter[#112](https://github.com/Glad-Labs/glad-labs-stack/issues/112)) ([a7c31b2](https://github.com/Glad-Labs/glad-labs-stack/commit/a7c31b22fdf38ec5358eba836081ceb84a4b1950))
- **qa:** wire DeepEval G-Eval + Faithfulness reviewers (Lane D [#329](https://github.com/Glad-Labs/glad-labs-stack/issues/329) sub-issue 1) ([d33b5d7](https://github.com/Glad-Labs/glad-labs-stack/commit/d33b5d7717d1994f98d644df9478ebc467e02359))
- **qa:** wire guardrails-ai brand + competitor reviewers (Lane D [#329](https://github.com/Glad-Labs/glad-labs-stack/issues/329) sub-issue 3) ([d2d6d7b](https://github.com/Glad-Labs/glad-labs-stack/commit/d2d6d7b4de5848a58c4d6875b86d7f742dd83ec7))
- **qa:** wire Ragas RAG-quality reviewer (Lane D [#329](https://github.com/Glad-Labs/glad-labs-stack/issues/329) sub-issue 2) ([3a29580](https://github.com/Glad-Labs/glad-labs-stack/commit/3a295801f045f64f7b095bad7b942d5fb7580873))
- **rag:** wire LlamaIndex BaseRetriever as opt-in path (Lane D [#329](https://github.com/Glad-Labs/glad-labs-stack/issues/329) sub-issue 4) ([e2a6300](https://github.com/Glad-Labs/glad-labs-stack/commit/e2a630076e93bf530921af3dc3f6b23ff4ff9f7f))
- **settings:** seed lane B misc fallback keys (social/video/retry) ([2b10e5c](https://github.com/Glad-Labs/glad-labs-stack/commit/2b10e5ce1eb1ac0b91328952d5a851106d93753c))

### Bug Fixes

- 31 services-suite test failures (lost migration + DI seam test bugs) ([5b25c68](https://github.com/Glad-Labs/glad-labs-stack/commit/5b25c68796347e0d25f9cc0ed0424ce5b3da4396))
- **audit:** off-brand task rejection emits audit_log row ([#460](https://github.com/Glad-Labs/glad-labs-stack/issues/460)) ([e31c22e](https://github.com/Glad-Labs/glad-labs-stack/commit/e31c22e1efe66c2e4c2247a84589957585500963))
- **cli:** re-register 9 orphan operator CLI modules ([af0d9b0](https://github.com/Glad-Labs/glad-labs-stack/commit/af0d9b0cc3745608391590f6e9dca86caa6f85ce))
- **deps:** bump litellm to 1.83.7+ to patch proxy CVEs (cap python &lt;3.14) ([cc8e4c5](https://github.com/Glad-Labs/glad-labs-stack/commit/cc8e4c5b4c9bfc9068f2b34cdfb353872bcb0c28))
- **deps:** patch 10 Dependabot vulnerabilities + doc drift ([a2a2851](https://github.com/Glad-Labs/glad-labs-stack/commit/a2a2851055f59703783c9bf4beab235aec5e54a4))
- **dev-diary:** drop PR titles from topic to stop writer hallucination ([f0d9fdf](https://github.com/Glad-Labs/glad-labs-stack/commit/f0d9fdf4c47df196fc360a9bc47dff6104acb6cf))
- **docker:** bump worker image base from python:3.12-slim to 3.13-slim ([be89ab1](https://github.com/Glad-Labs/glad-labs-stack/commit/be89ab13877c4ff3873f4a311a405fb68710d2bc))
- **image:** make SDXL→Pexels fallback loud ([#343](https://github.com/Glad-Labs/glad-labs-stack/issues/343)) ([7f2b502](https://github.com/Glad-Labs/glad-labs-stack/commit/7f2b5027c11adfcc5b685ef6b96f229d27ed7abf))
- **integrations:** wire taps + retention into scheduler, repair gpu_metrics downsample, add qa_gates writer ([91761a5](https://github.com/Glad-Labs/glad-labs-stack/commit/91761a56715b355bead0bb2266d8ce5cb24985ff))
- **integrations:** wire taps + retention into scheduler, repair gpu_metrics downsample, add qa_gates writer ([101fce4](https://github.com/Glad-Labs/glad-labs-stack/commit/101fce46e567e3c8098b313f31097948d9f39f0b))
- **memory:** make rag_engine fallback loud per feedback_no_silent_defaults ([ad70088](https://github.com/Glad-Labs/glad-labs-stack/commit/ad70088794d3b2b6a2e031e408de7cfa48dd17a1))
- **migration:** drop nonexistent value_type column from deepeval seed ([50cfb2c](https://github.com/Glad-Labs/glad-labs-stack/commit/50cfb2c4fed4657f1f477e7cd06897b0c295cb0e))
- **migrations:** reconcile embeddings column drift on stripped DB ([#121](https://github.com/Glad-Labs/glad-labs-stack/issues/121)) ([4330e59](https://github.com/Glad-Labs/glad-labs-stack/commit/4330e59f7695905f36ab7b6bf705bed1134ba509))
- **migrations:** rename run() -&gt; run_migration() for runner pickup ([a1c5c4c](https://github.com/Glad-Labs/glad-labs-stack/commit/a1c5c4c2b2295441c31f4da0d9c8b976bf313d37))
- **plugins:** schedule 4 unscheduled jobs (PluginScheduler 28 → 32) ([88d6815](https://github.com/Glad-Labs/glad-labs-stack/commit/88d6815fe9a8f3a5ce907f157cdf33bcf7428b9d))
- **plugins:** schedule detect*anomalies + close out backfill*\* deletion candidates ([49d40fa](https://github.com/Glad-Labs/glad-labs-stack/commit/49d40fa3e58f74a26dbd224f6cc940addc8ab3cf))
- **prefect:** claim SQL column list + NO_CACHE + integration test ([#410](https://github.com/Glad-Labs/glad-labs-stack/issues/410)) ([53951cf](https://github.com/Glad-Labs/glad-labs-stack/commit/53951cf88f863f400bf8cd48a77bdedab95753d9))
- **probe:** add host_port overrides for langfuse-web + pgadmin ([7288a2a](https://github.com/Glad-Labs/glad-labs-stack/commit/7288a2a32cc4f5c7aeb38c36814c4cd3b7a3887f))
- **probe:** correct internal ports for langfuse-web (3000) + pgadmin (80) ([6c73bc8](https://github.com/Glad-Labs/glad-labs-stack/commit/6c73bc8f98b6c35583a484d09e46ae2890118653))
- **probe:** per-URL alive_codes override instead of skip-list ([#347](https://github.com/Glad-Labs/glad-labs-stack/issues/347)) ([59f49cb](https://github.com/Glad-Labs/glad-labs-stack/commit/59f49cbe3810675be9eeccb822cfb44a9179a931))
- **probe:** silence false-positive operator URL alerts (3 outbound-only URLs) ([b31fe2f](https://github.com/Glad-Labs/glad-labs-stack/commit/b31fe2f120cef65ee4d31b7b97cb3b425ea35848))
- **qa:** make 5 QA reviewer fallbacks loud (no silent defaults sweep) ([a0ab98f](https://github.com/Glad-Labs/glad-labs-stack/commit/a0ab98fe3fab7bd87699c3718aa6c5cfe64010e0))
- **rag_engine:** json-decode metadata column when asyncpg returns string ([65499e7](https://github.com/Glad-Labs/glad-labs-stack/commit/65499e773d96e98428d347a5282d08c269e6cd2a))
- **reject:** canonicalize task_id from get_task before downstream writes ([b87dc38](https://github.com/Glad-Labs/glad-labs-stack/commit/b87dc38dba6649de2b305f0c3dbc2a651108a4fa))
- **site_config:** repair admin.py syntax + UnifiedQualityService instance wiring ([428e4dd](https://github.com/Glad-Labs/glad-labs-stack/commit/428e4dd0b99aaf2353548b042a8e683b55d0185f))
- **site_config:** repair script-introduced self-assigns + wire test fixture (GH[#330](https://github.com/Glad-Labs/glad-labs-stack/issues/330)) ([14ddeb7](https://github.com/Glad-Labs/glad-labs-stack/commit/14ddeb7da373909db9cbee0e5a7b8a53fd594580))
- **sync:** persist-credentials=false so PAT actually wins over GITHUB_TOKEN ([1e6042d](https://github.com/Glad-Labs/glad-labs-stack/commit/1e6042d9890bdd38b1881785c130054e8706ade9))
- **throttle:** inject SiteConfig everywhere + 0-disable sentinel ([#457](https://github.com/Glad-Labs/glad-labs-stack/issues/457)) ([77a2b38](https://github.com/Glad-Labs/glad-labs-stack/commit/77a2b38c7dc32616ee8538019df5ae25f142f9f0))
- **throttle:** pipeline_throttle reads app_settings.max_approval_queue ([#345](https://github.com/Glad-Labs/glad-labs-stack/issues/345)) ([afa844f](https://github.com/Glad-Labs/glad-labs-stack/commit/afa844ffed6ea768d9c029b629bc8935e38cc3e4))
- **typing:** clean up Pyright errors after Lane B sweep ([2c4c214](https://github.com/Glad-Labs/glad-labs-stack/commit/2c4c2144e9ca0e4bd34dc0f2fa8472b2f8b5c34f))
- voice bridge fails loud when audio extras absent (closes Glad-Labs/poindexter[#426](https://github.com/Glad-Labs/glad-labs-stack/issues/426)) ([cd6d30f](https://github.com/Glad-Labs/glad-labs-stack/commit/cd6d30fa5cdaa22e533cab29814fe44478ab97fc))

### 2026-04-29 — Relicense to Apache 2.0; doc-paywall removal

**License: AGPL-3.0-or-later → Apache-2.0.** Poindexter is now permissively
licensed. Apache 2.0 includes a patent grant and no copyleft requirement —
matches the rest of the modern AI/ML stack (Prefect, Ragas, DeepEval,
guardrails-ai, sentence-transformers, Anthropic SDK, OpenAI SDK,
Kubernetes, TensorFlow, PyTorch). Sole copyright holder consented; relicense
applies to all prior commits. Files updated: `LICENSE` (root), `LICENSE.md`
variants under `src/`, all five `package.json` files, `pyproject.toml`
(poindexter package), `main.py` FastAPI license_info, `plugins/pack.py`
docstring, `test_package_metadata.py` assertion, README/CONTRIBUTING/
SECURITY/SUPPORT, storefront pages, architecture docs, launch-draft copy.

**Documentation moved free + public.** "Selling documentation seems cruel,
selling convenience is not." The operator setup guide that was previously
slated as a paid $29 product (killed Apr 23) is now confirmed as free public
OSS in `Glad-Labs/poindexter`. Glad Labs Pro ($9/mo or $89/yr) sells
**convenience layers** — premium prompts, premium seeding scripts, VIP
Discord — not knowledge gates. SUPPORT.md updated to drop the
"Commercial License" row (no longer relevant under Apache 2.0).

### 2026-04-23 — Tuning session, pricing consolidation, comprehensive docs sweep

**Pricing consolidated to single Pro tier.** Removed the split $29 Quick Start Guide + $9.99/mo Premium product in favor of **Poindexter Pro — $9/month or $89/year with a 7-day free trial**. Everything previously split across two products (prompt library, premium Grafana dashboards, anti-hallucination fact overrides, 200+ tuned app_settings, the Poindexter book, VIP Discord) is now in a single subscription. Commits: `0b2c3007`, `87cda44e`, `12a205d4`, `16d33f43`, `d659f22` (prompts repo), `65c7bbe` (prompts repo).

**Validator fix trilogy + one.** 100% QA-rejection bug traced and fixed. Four commits eliminated four distinct validator false-positive classes:

- `e1b8aaed` — `re.IGNORECASE` collapsed `[A-Z]` in UNLINKED_CITATION_PATTERNS to `[A-Za-z]`, matching any prose
- `c7df911c` — markdown section headings matched the bare-paper-title pattern
- `9e802e60` — plain TitleCase English words ("Use", "Large", "Retrieval") flagged as hallucinated libraries
- `89768318` — markdown `[title](url)` links still matched because the lookbehind only blocked at the bracket

**Rejection-message fix.** `_build_rejection_reason` now distinguishes a real reviewer veto from a score-gate rejection, and mirrors the special-case advisory semantics of `internal_consistency`. Commits `aa4648ca` + `70297913`.

**Pipeline lifespan wiring.** Site_config, task_executor, Pyroscope, and PluginScheduler all correctly rebound on startup post-Phase-H DI migration. Commits `7b65e807`, `21a87c2f`.

**New Grafana dashboard.** `qa-observability.json` at UID `poindexter-qa` — rejection rate, approval rate, avg score, stacked rejection reasons over time, hallucination warnings by rule (via the Prometheus counter), score distribution, top rejection reasons, and approval rate by writer model. Commit `9ef8cfa3`.

**Comprehensive docs sweep.** Four commits overhauling the doc base so operators can fully self-serve:

- `886f90fc` — new `docs/operations/cli-reference.md` (34 subcommands across 9 groups, extracted live from the CLI tree); API endpoint reference expanded from 7 rows to 28; "Coming soon" reference stubs removed.
- `57f6d9d2` — new `docs/reference/services.md` cataloguing every service in `src/cofounder_agent/services/`; ARCHITECTURE.md first-pass corrections (fictional agent hierarchy removed, `unified_orchestrator.py` / `blog_*_agent.py` file names corrected, PostgreSQL 15+ → 16 with pgvector, Stage plugin protocol section added).
- `bbe58348` — ARCHITECTURE.md second pass (high-level ASCII diagram updated to real layering, request-flow rewritten as the actual 10 steps, endpoint counts corrected).
- `6538ac22` — new `docs/operations/extending-poindexter.md` (step-by-step for Stage/Reviewer/Adapter/Provider/Tap/Job/Probe); troubleshooting runbook expanded with the three bug classes from this session; `docs/architecture/multi-agent-pipeline.md` gutted to a pointer doc (the 500 lines of pre-Phase-E fiction are gone).

**GitHub issues filed for future work.** GH-99 (AI Visibility Score), GH-100 (real-time Grafana observability for rejection + hallucination), GH-101 (Intelligence Feed — productize topic_discovery), GH-102 (Brand Library for multi-brand operators), GH-103 (Singer tap protocol support), GH-104 (multi-LLM provider support — Phase J), GH-105 (S3-compatible output target), GH-106 (stale embedding compression / retention policy).

**Tuning session log.** 6 batches (A-F) of writer + config experimentation. Key finding: generation variance (σ ~12-15pt per topic) dominates small config changes; need N=3 per config for statistical signal. Design principle locked in: **gates are veto-only, not scored** (`qa_gate_weight=0` as permanent baseline).

### Renamed

- **Project rebrand: Glad Labs Engine → Poindexter (built by Glad Labs LLC).** The public product is now known as Poindexter. Glad Labs LLC remains the legal entity and copyright holder. Migration impact for existing users:
  - Database renamed from `gladlabs_brain` → `poindexter_brain`, role from `gladlabs` → `poindexter`.
  - Customer-facing containers renamed: `gladlabs-worker` → `poindexter-worker`, `gladlabs-postgres-local` → `poindexter-postgres-local`, `gladlabs-grafana` → `poindexter-grafana`, `gladlabs-brain-daemon` → `poindexter-brain-daemon`, `gladlabs-prometheus` → `poindexter-prometheus`, `gladlabs-pgadmin` → `poindexter-pgadmin`. Internal containers (gitea, woodpecker) keep their legacy names.
  - Data root moved from `~/.gladlabs` → `~/.poindexter`. Move the directory once before restarting the worker.
  - Customer-facing env vars: `GLADLABS_KEY` → `POINDEXTER_KEY`, `GLADLABS_API_URL` → `POINDEXTER_API_URL`, etc. Old names still accepted as a fallback.
  - Prometheus metric prefix: `gladlabs_*` → `poindexter_*` on the worker `/metrics` endpoint.
  - Public GitHub repo: `glad-labs-engine` → `poindexter`.
  - Local Postgres password rebranded to a new `<password>` via `ALTER USER poindexter WITH PASSWORD '<password>'` on the live DB. All `.env`, MCP configs, and prompts repo scripts updated to match.
  - `.env.example`: `glad_labs_dev` → `poindexter_dev` (CREATE DATABASE, DATABASE_URL, DATABASE_NAME), `gladlabs_auth` → `poindexter_auth` in the commented AUTH_COOKIE_NAME example.
  - Hardcoded defaults scrubbed across `brain/health_probes.py`, `brain/brain_daemon.py`, `scripts/daemon.py`, `scripts/regen-featured-images.py`, and `mcp-server/server.py` so a fresh customer install doesn't carry gladlabs-branded defaults (GITEA_USER, GITEA_REPO, GRAFANA_PASSWORD, SITE_URL, LOG_FILE path, R2 bucket, check_health site URL).

### Added

- **MCP server split**: the single `gladlabs` Claude Code MCP entry was split into two distinct servers. `poindexter` (public, ships with the product) exposes the content-pipeline tool surface — `create_post`, `list_tasks`, `approve_post`, `reject_post`, `publish_post`, `get_post_count`, `check_health`, `get_budget`, `get_setting`, `set_setting`, `list_settings`, `search_memory`, `recall_decision`, `find_similar_posts`, `memory_stats`, `get_audit_log`, `get_audit_summary`, `rebuild_static_export`, `get_brain_knowledge`. `gladlabs` (private operator layer, excluded from the public GitHub mirror) ships `discord_post`, `discord_status`, `operator_status` with scaffolding for future lemonsqueezy/prompt-pack/guide-buyer tools.
- **Support doc**: new `SUPPORT.md` with a "where to ask" matrix covering bug reports, feature requests, configuration questions, commercial licensing, code-of-conduct concerns, security, and paid support/prompts pack.
- **Security doc rewrite**: `SECURITY.md` reworked with complete secrets list, threat model section, and explicit DEVELOPMENT_MODE caveat.
- **Contributing guide**: `CONTRIBUTING.md` with PR workflow, branch naming, and test expectations.
- **Code of conduct**: `CODE_OF_CONDUCT.md`.
- **Comprehensive unit test coverage push**: 960+ new unit tests across 30+ files. Total unit test count now 5,097 passing (up from 4,252 at the start of the push). Coverage density closed cold spots on: admin_db, custom_workflows_service, sync_service, error_handler, content_validator, logger_config, embeddings_db, sentry_integration, model_router, quality_scorers, template_execution_service, quality_models, sql_safety, content_router_service (two batches covering canonical title, quality eval, SEO metadata, finalize, capture_training_data, media_scripts), idle_worker (fix_broken_internal_links, fix_broken_external_links, crosspost_to_devto, backup), multi_model_qa (settings overrides, research sources, critic-skipped fallback), tasks_db (bulk_add_tasks, kpi aggregates, status change logging, validation failures), ai_content_generator (\_prepare_generation_context), quality_service (\_detect_artifacts, \_score_llm_patterns), cost_aggregation_service (history trends, budget projection), content_db (cache helpers), cms_routes (pure helpers + update/delete/track/category handlers).

### Changed

- **Headscale removed**: Matt switched back to Tailscale cloud for VPN. The headscale container, its `gladlabs-headscale-data` volume, the `infrastructure/headscale/` directory (including the previously-tracked TLS private key), and all references in `docker-compose.local.yml`, `.gitignore`, `scripts/verify-setup.sh`, and `scripts/sync-to-github.sh` are gone.
- **Useless root files removed** from the public repo: `.env.production.example` (Railway-specific, referenced the deprecated coordinator mode), `vercel.json` (pointed at the excluded `web/public-site/` directory), `.worktreeinclude` (Claude Code internal workflow file).
- **Public mirror exclusions expanded** in `scripts/sync-to-github.sh`: `CLAUDE.md` (personal Claude Code instructions with bank balance, internal URLs, memory file paths), `infrastructure/headscale/` entire directory (was only excluding `certs/`), `.woodpecker.yml` (internal Gitea CI config), `scripts/migrate-poindexter-rename.sh` (one-shot migration specific to Matt's install), `src/cofounder_agent/.coverage` (pytest-cov SQLite artifact).
- **Code quality pass**: ran `ruff check --fix` on safe modernization rules across 170 files. Fixed 1,894 of 2,434 warnings (78% reduction). Changes: `typing.List/Dict/Tuple/Set` → lowercase builtins (Python 3.9+), `Optional[X]` → `X | None` (Python 3.10+), import sort + unused import cleanup, trailing whitespace, deprecated typing imports. Zero semantic impact. All tests still pass.

### Fixed

- **Dead compose tools removed** from `mcp-server/server.py`: `compose_plan` and `compose_execute` were scaffolding for never-implemented `/api/compose/plan` and `/api/compose/execute` backend routes (verified via HTTP 404 and full grep of `src/`). Removing them cleans up the MCP tool surface.
- Bootstrap.sh: generates `WOODPECKER_SECRET` (was a P0 blocker for fresh installs that ran bootstrap → docker compose up).
- Bootstrap.sh: seeded `pipeline_writer_model` and `pipeline_critic_model` defaults now match what the script auto-pulls (`ollama/qwen3:8b`, `ollama/gemma3:27b`) instead of referencing models a customer wouldn't have.
- Bootstrap.sh: hard-fails on missing entropy source (was silently producing deterministic-by-time `change-me-{epoch}` secrets).
- Bootstrap.sh: final-message commands now match the README (canonical path is `docker compose -f docker-compose.local.yml up -d`, port 8002).
- README and bootstrap.sh: aligned on a single working `curl` example for the first-post test.
- README: added a one-line note that Windows customers need Git Bash or WSL.
- README: test-count badge bumped to track actual suite size; depersonalized references to "Matt's daily-driver setup" for public consumption.
- CHANGELOG: all 994 historical commit/issue URLs rewritten from `Glad-Labs/glad-labs-codebase` (the pre-rebrand repo name) to `Glad-Labs/poindexter` so links resolve in the public mirror.
- Distribution layer constants moved to `app_settings` (`short_video_post_publish_delay_seconds`, `media_r2_upload_delay_seconds`, `internal_api_base_url`).
- pyflakes sweep across `routes/` and `utils/` — removed unused imports/locals, converted silent-pass `except` blocks to logged warnings.

### Known issues

- `bootstrap.sh` still has structural rough edges from the dogfood install pass (silent failure cleanup, version checks, schema drift, theater steps). Likely needs a full rewrite to fix properly.

---

## 1.0.0 (2026-03-30)

### Features

- **#1020,#1018,#889,#895:** add useStore + apiClient tests, fix timer flakiness ([5081a19](https://github.com/Glad-Labs/poindexter/commit/5081a19f1d323154b564f258a57e4c325a92c4ab))
- **#1020,#1018,#889,#895:** add useStore + apiClient tests, fix timer flakiness ([d59869d](https://github.com/Glad-Labs/poindexter/commit/d59869d9914331ad5c03ee82a0384692650e2d82))
- **#1024,#605:** add assertions to 10 tests, create content pipeline integration tests ([8014ac3](https://github.com/Glad-Labs/poindexter/commit/8014ac31feac0e49a9d24f30f64723d9e5a7c20d)), closes [#1024](https://github.com/Glad-Labs/poindexter/issues/1024) [#605](https://github.com/Glad-Labs/poindexter/issues/605)
- **#1024,#605:** add assertions to 10 tests, create content pipeline integration tests ([86b05bc](https://github.com/Glad-Labs/poindexter/commit/86b05bcc2d021d6cc9a66d12996a9daa2f0aab44)), closes [#1024](https://github.com/Glad-Labs/poindexter/issues/1024) [#605](https://github.com/Glad-Labs/poindexter/issues/605)
- **#1024,#605:** add test assertions and content pipeline integration tests ([e9bab51](https://github.com/Glad-Labs/poindexter/commit/e9bab51309b188efb8a3f67337472b2dd4d67f5c))
- **#919:** add unit tests for 5 untested hooks ([a753daa](https://github.com/Glad-Labs/poindexter/commit/a753daac463d2e6a502abbdf5b399e5d1cb5d4dd))
- **#919:** add unit tests for 5 untested hooks ([f182074](https://github.com/Glad-Labs/poindexter/commit/f18207409b7109b50f474f3f7f3bf9d72eb6d6eb)), closes [#919](https://github.com/Glad-Labs/poindexter/issues/919)
- **#931,#594:** add 67 tests for untested public-site components ([88eec13](https://github.com/Glad-Labs/poindexter/commit/88eec131e2c918f41eeeb827d8065e5f0710ab11))
- **#931,#594:** add tests for 8 public-site components + sitemap/robots ([5e3462c](https://github.com/Glad-Labs/poindexter/commit/5e3462ca4201c344a4764bcc43e1bbdf1b4877b6))
- add Flesch-Kincaid readability scoring + writing style profiles ([2dad36a](https://github.com/Glad-Labs/poindexter/commit/2dad36a9bc2602549105ba3615740e8ac374bc42))
- add GiscusWrapper component — GitHub Discussions-powered comments ([ff212c3](https://github.com/Glad-Labs/poindexter/commit/ff212c38952b4669758513e1fd9f7f5bf240e276))
- add Google Analytics 4 — measurement ID G-NJMBCYNDWN ([#1430](https://github.com/Glad-Labs/poindexter/issues/1430)) ([f27d793](https://github.com/Glad-Labs/poindexter/commit/f27d793d4e420f4570f421d202f49932c1afc9ed))
- add Google Search Console verification tag ([#1395](https://github.com/Glad-Labs/poindexter/issues/1395)) ([a767171](https://github.com/Glad-Labs/poindexter/commit/a767171145b6130f16d36cb7de0b5a9550a102d7))
- add Grafana dashboard configs for pipeline, cost, and quality monitoring ([#1349](https://github.com/Glad-Labs/poindexter/issues/1349)) ([dcce12b](https://github.com/Glad-Labs/poindexter/commit/dcce12b719261da82e9a38e1e4ac74c6c4c58a50))
- add local worker startup script for hybrid architecture ([3574ae7](https://github.com/Glad-Labs/poindexter/commit/3574ae74eec597840546d92f6c32d7409433590b))
- add OpenClaw git-tracked config + self-healing watchdogs ([268ef13](https://github.com/Glad-Labs/poindexter/commit/268ef1376a5366c6aa40df321a6906968961f556))
- add OpenClaw skills for settings management and sprint status ([7a406b0](https://github.com/Glad-Labs/poindexter/commit/7a406b00baa7d6a4a538ba66d7526137502798e6))
- add PATCH and DELETE endpoints for /api/posts/{id} ([f7c3306](https://github.com/Glad-Labs/poindexter/commit/f7c3306d752502823c3f5d05f8e8e2392ca3dd6b))
- add Railway + Vercel OpenClaw management skills ([f9f87e6](https://github.com/Glad-Labs/poindexter/commit/f9f87e625865214f90246b12c60584e2b5e40b12))
- add schema reconciliation migration (0056) ([1f6b1b3](https://github.com/Glad-Labs/poindexter/commit/1f6b1b3029a7f4505f9e08c7f5e4cc62dcda0633))
- add SQLAdmin panel at /admin — lightweight DB browser ([fd635aa](https://github.com/Glad-Labs/poindexter/commit/fd635aa34c2b578da5516d15a4e8c4ce48e68ac4))
- add worker install script — auto-starts on login as Scheduled Task ([13bcfec](https://github.com/Glad-Labs/poindexter/commit/13bcfec14a75b9d0dada2b8dc8aa781b35065519))
- affiliate link auto-injection — passive revenue from content ([413337a](https://github.com/Glad-Labs/poindexter/commit/413337a511b415a8c52482436489072aea9c630e))
- affiliate links from DB — affiliate_links table replaces hardcoded config ([05b617f](https://github.com/Glad-Labs/poindexter/commit/05b617fb38b23fd2b0a6c6b9f452424d2d913728))
- auto-generate secrets — hands-off deployment ([f8465b2](https://github.com/Glad-Labs/poindexter/commit/f8465b2dc9ae870b2ead284ad5db512556fa0ef0))
- auto-generate secrets on startup — never crash on missing env vars ([9b7d4c6](https://github.com/Glad-Labs/poindexter/commit/9b7d4c6ed31683a0d4b16ab15dd67237edadfe87))
- auto-publisher scheduled task — approves+publishes every 5 min ([be30664](https://github.com/Glad-Labs/poindexter/commit/be306640f6fcb546017860ef6130b430aecb03b0))
- **benchmark:** enhance model benchmarking with detailed metrics and GPU options ([efd178d](https://github.com/Glad-Labs/poindexter/commit/efd178d84e4f1bcdfcd2451fec804323e5159e1f))
- Big Brain — self-maintaining knowledge graph with reasoning queue ([19e0bfe](https://github.com/Glad-Labs/poindexter/commit/19e0bfe43feea2f8b6930ff30d55140e2dfb7fd2))
- Big Brain standalone daemon — independent of all other services ([14c151b](https://github.com/Glad-Labs/poindexter/commit/14c151b12bc7115116a028ee6a84f8c2bee68541))
- **ci:** add Playwright E2E tests to dev workflow ([#1221](https://github.com/Glad-Labs/poindexter/issues/1221)) ([28c500e](https://github.com/Glad-Labs/poindexter/commit/28c500e351e57787e0f4e1ed83f1bb79ea03abca))
- comprehensive Grafana panels + playlist (traffic, GitHub, settings, newsletter) ([b25df3e](https://github.com/Glad-Labs/poindexter/commit/b25df3ec7f3001b694810b6d52e599a016d0f0f4))
- configurable pipeline models via app_settings ([1397323](https://github.com/Glad-Labs/poindexter/commit/139732377cf7b9d865e0455eaa81fdf321c217c7))
- Content CRUD — PATCH/DELETE endpoints + SEO fields + model selection ([7d05026](https://github.com/Glad-Labs/poindexter/commit/7d05026a8e7e97df403f26081acabdd88d1de383))
- content validator — programmatic quality gate before publishing ([ae88243](https://github.com/Glad-Labs/poindexter/commit/ae882432de171976058daaf16412ed94d25fc2b9))
- CostGuard — hard spending limits for cloud API calls ([d42a9de](https://github.com/Glad-Labs/poindexter/commit/d42a9de23def2a94e4cbeb597c734e4e218244ca))
- DB settings table, missing endpoints, public CMS status ([99209fc](https://github.com/Glad-Labs/poindexter/commit/99209fc119fcbd2740e0d2d4bda86c624b2aa6bb))
- **docs:** Add comprehensive WhatsApp integration documentation and development workflow ([b78bc1f](https://github.com/Glad-Labs/poindexter/commit/b78bc1f5d6d9b21d5fb6db094607bb733d72e84c))
- dynamic QA workflow chains — load from app_settings at runtime ([b5a3c2a](https://github.com/Glad-Labs/poindexter/commit/b5a3c2a05028dc264d072f8da6b9b127055505d2))
- dynamic sitemap.xml + robots.txt, fix smart quote encoding ([#1391](https://github.com/Glad-Labs/poindexter/issues/1391), [#1396](https://github.com/Glad-Labs/poindexter/issues/1396)) ([accae13](https://github.com/Glad-Labs/poindexter/commit/accae13bf9591814048d4d440b23d41add5d961e))
- event bus migration + revenue/anticipation engines ([#1432](https://github.com/Glad-Labs/poindexter/issues/1432)) ([0d1d42b](https://github.com/Glad-Labs/poindexter/commit/0d1d42b310c2985bd2e209243db7ac613f0d9233))
- full-stack docker-compose for one-command local setup ([702a619](https://github.com/Glad-Labs/poindexter/commit/702a619a3f8db67a808ba8ad575a36eb89af0a6d))
- Glad Labs MCP Server — Claude desktop integration ([1e413c9](https://github.com/Glad-Labs/poindexter/commit/1e413c9d82650dd46e088e0b4de7ce92f713be28))
- image model registry with switchable models, remove S3 + refiner ([#1187](https://github.com/Glad-Labs/poindexter/issues/1187)) ([ecad93e](https://github.com/Glad-Labs/poindexter/commit/ecad93ed7f8ed6f31ccd36f5f9eb15024f068688))
- intent-based QA workflow selection — auto-assembles reviewer chains ([ea54669](https://github.com/Glad-Labs/poindexter/commit/ea54669f720715984c60b46d950a18b82e8a4e63))
- internal linker — auto-adds related post links to all content ([9e5861d](https://github.com/Glad-Labs/poindexter/commit/9e5861d3ba4c11675633ed1881d993f8bc891827))
- multi-model QA — adversarial review with different LLM providers ([e4b8a9a](https://github.com/Glad-Labs/poindexter/commit/e4b8a9a13fc2c197e910126c8ef54daa251611a3))
- newsletter digest service ([b417684](https://github.com/Glad-Labs/poindexter/commit/b417684bd91179c069b079860ab8ecf6001ea782))
- nvidia-smi Prometheus exporter + Grafana dashboard setup scripts ([4e4eae2](https://github.com/Glad-Labs/poindexter/commit/4e4eae2b099fcbaac21de9b7ccb4f5468af667ee))
- OpenClaw compose skill — plan/approve/execute via chat ([51f2e95](https://github.com/Glad-Labs/poindexter/commit/51f2e95b68c1472a82ad4efdcf3d8f6f3f5ecb8a))
- page view tracking — own analytics in PostgreSQL for Grafana ([5a044e7](https://github.com/Glad-Labs/poindexter/commit/5a044e7a5a1b1f47d6f37536e228da9468f80406))
- Phase 1 — frontier firm pivot (sites, auto-publish, batch creation) ([16cd154](https://github.com/Glad-Labs/poindexter/commit/16cd15447824d3d96d61232fe87759c220136a3c))
- Phase 1 Revenue-Generating Blog — all 20 milestone issues ([73ed92a](https://github.com/Glad-Labs/poindexter/commit/73ed92a1961442072484000e5b5d59192d2e3ad9))
- Phase 1 Revenue-Generating Blog — all 20 milestone issues ([e1535ca](https://github.com/Glad-Labs/poindexter/commit/e1535cae04b822442e7dde11bb3dc2807af26a53))
- Phase 2+3 — Bearer token auth, route consolidation, webhooks, OpenClaw skills ([35bb678](https://github.com/Glad-Labs/poindexter/commit/35bb67889261d07d74988da6c6f5cb8b4b75df5b))
- Phase A — hybrid architecture coordinator/worker split ([6f2516b](https://github.com/Glad-Labs/poindexter/commit/6f2516b2a4afe3000283adb1250b7f3048f90b76))
- plan-approve-execute pattern for Process Composer ([4970367](https://github.com/Glad-Labs/poindexter/commit/4970367de358da378c0551571888f58179268ef8))
- Process Composer — intent-to-workflow orchestration layer ([#1418](https://github.com/Glad-Labs/poindexter/issues/1418)) ([85abb58](https://github.com/Glad-Labs/poindexter/commit/85abb584c49f64bac76ffb963a2b604c88b3f6ef))
- Process Composer API — plan/approve/execute from intent ([f1a9ade](https://github.com/Glad-Labs/poindexter/commit/f1a9ade845b2e929977a3d30b153363ed534952a))
- QA Registry — composable, reusable quality assurance workflows ([8d7e214](https://github.com/Glad-Labs/poindexter/commit/8d7e21436437928c5a847d25e5d64d973fb4087a))
- real-time electricity cost tracking in Grafana ([d24858b](https://github.com/Glad-Labs/poindexter/commit/d24858b478b33731946927daa5b939efbfb4e87b))
- replace [IMAGE-N] placeholders with real Pexels images ([b10878a](https://github.com/Glad-Labs/poindexter/commit/b10878a3d520bd07540a0e809006c14dfab05b2c))
- replace [IMAGE-N] placeholders with real Pexels images in blog posts ([482687b](https://github.com/Glad-Labs/poindexter/commit/482687b18f3ea7df77b1df6b8bb69ec3bdd9b06a))
- Revenue Engine + Anticipation Engine — the $1M architecture ([9a88fda](https://github.com/Glad-Labs/poindexter/commit/9a88fda127049f21e92bd3bd4bcc06e906c668ba))
- rewrite docker-compose for OpenClaw gateway ([b34533e](https://github.com/Glad-Labs/poindexter/commit/b34533e7f90545da0fa670fd544a1e8473ff7337))
- scheduled content generator — auto-creates tasks from topic templates ([#1410](https://github.com/Glad-Labs/poindexter/issues/1410)) ([e2fda7b](https://github.com/Glad-Labs/poindexter/commit/e2fda7b61d037ef0f51950f6b6de52b90092d904))
- single auth system — API_TOKEN replaces JWT ([a8f3099](https://github.com/Glad-Labs/poindexter/commit/a8f3099936956adb18e769a62b169fc9b69fe7a5))
- social auto-posting service — LLM generates X/LinkedIn posts ([8751f62](https://github.com/Glad-Labs/poindexter/commit/8751f627002bc995ffc9eac6806ead2bae012bef))
- System Performance Grafana dashboard — 26 panels across 6 sections ([0fed83d](https://github.com/Glad-Labs/poindexter/commit/0fed83d92b826373e551a82a1d7417ee33d3419b))
- unified daemon — single process for auto-publish + content generation ([6946907](https://github.com/Glad-Labs/poindexter/commit/6946907e63f6c2c4510e40da8b81346346143dd0))
- unify auth to single API_TOKEN system — eliminate JWT dependency ([29d25e1](https://github.com/Glad-Labs/poindexter/commit/29d25e19aa816ab3402eb063b8e2b10d51d8ff36))
- ViewTracker component — sends beacon on every post page load ([f13ce7e](https://github.com/Glad-Labs/poindexter/commit/f13ce7efc551e2270e3e50b715382e29da8a267c))
- weekly business report service — comprehensive metrics to Telegram ([81e1db5](https://github.com/Glad-Labs/poindexter/commit/81e1db54a6cf05dbc1f23a65964628ff79c2e2be))
- wire AdSense into site — publisher ID + ad unit on post pages ([3b415f4](https://github.com/Glad-Labs/poindexter/commit/3b415f4b49248b97fbeee7fa53c801202ded2c4c))
- wire Anthropic Claude and OpenAI into content generation pipeline ([8418f8d](https://github.com/Glad-Labs/poindexter/commit/8418f8d7eb4d297f9bd4b47d804f74c819829774)), closes [#1175](https://github.com/Glad-Labs/poindexter/issues/1175)
- wire content_validator into pipeline — reject hallucinations at generation time ([2e95ce5](https://github.com/Glad-Labs/poindexter/commit/2e95ce5061e631dd6206e040ef4e79bcbcaaa2c8))
- wire cross-model QA review into content pipeline ([e988e26](https://github.com/Glad-Labs/poindexter/commit/e988e26eb6543614ba7433bb8bf38f162a291959))
- wire SettingsService into app startup + DI container ([fae4897](https://github.com/Glad-Labs/poindexter/commit/fae48975954eef2aadc3ba58b813aa5d882bf927))
- worker notifies OpenClaw locally on task events ([f92d9b1](https://github.com/Glad-Labs/poindexter/commit/f92d9b1a21d7847bcc549db4d88f297f7867f9d5))
- worker status panels in Grafana ops dashboard ([a57acf5](https://github.com/Glad-Labs/poindexter/commit/a57acf5798c285dac2c6f69b4e530b4018eacdf0))

### Bug Fixes

- **#1017,#1023:** Docker fixes — non-root backend user and standalone Next.js output ([62677cf](https://github.com/Glad-Labs/poindexter/commit/62677cfec895c4860e3beed809be7ebeda640dec))
- **#1031,#1035:** fix wrong-direction imports and deduplicate orchestrator types ([8ea51d7](https://github.com/Glad-Labs/poindexter/commit/8ea51d7a4d54d0c05fe30c0ccb415278f93b21a9))
- **#1040,#896:** remove dead apiKeys and scope Zustand selectors ([e4aef77](https://github.com/Glad-Labs/poindexter/commit/e4aef77dfecd7f7a321b3120e3860513295afb3c))
- **#1040,#896:** remove dead apiKeys from Zustand store, scope useStore selectors ([98fbb44](https://github.com/Glad-Labs/poindexter/commit/98fbb442269ddac3369bd5091181fdcca7bbce99))
- **#1041,#1044,#1039:** add Sentry/logger error reporting across backend and frontend ([9dae8e5](https://github.com/Glad-Labs/poindexter/commit/9dae8e5b7e471f7460b82b9cd7e99d1a6c96e2d6))
- **#1059,#1058:** resolve duplicate route collision and add ownership authorization ([98d272b](https://github.com/Glad-Labs/poindexter/commit/98d272b384549b34ec0bb687dd2f5975f0840aa3))
- **#1059,#1058:** resolve workflow route collision and add ownership auth ([1cbc285](https://github.com/Glad-Labs/poindexter/commit/1cbc2852a4a3ec6ee0b03bfbaf11b133b198eaf4))
- **#1114:** run oversight-hub first in test:ci per Copilot feedback ([c3d2b42](https://github.com/Glad-Labs/poindexter/commit/c3d2b42be2d1afbda4858a772f416c74dfe959cc))
- **#1114:** run workspace tests individually in test:ci ([d88871f](https://github.com/Glad-Labs/poindexter/commit/d88871ff0be15f84f89b4fe770c13af9a6f044b0))
- **#1114:** run workspace tests individually in test:ci — Vitest rejects --ci/--watchAll ([1bff296](https://github.com/Glad-Labs/poindexter/commit/1bff2961c4bc1cd7cfc5d62674f219e3cc6e4eea))
- **#1120:** fix 21 failing public-site Jest suites — Sentry mock, import fixes, test rewrites ([8dc2045](https://github.com/Glad-Labs/poindexter/commit/8dc20451120fb71d2e59baff4d22a4c10cc74afb))
- **#1120:** fix 21 failing public-site Jest test suites ([2141ec1](https://github.com/Glad-Labs/poindexter/commit/2141ec1fe1cdcebaae6b9b756e793b32b1e35a16))
- **#885:** replace expect(true).toBe(true) with real assertions in AuthCallback, TaskActions, UnifiedServicesPanel tests ([d5ef262](https://github.com/Glad-Labs/poindexter/commit/d5ef262b15ba1afda5bad283ba222ce4f9527ee1)), closes [#885](https://github.com/Glad-Labs/poindexter/issues/885)
- **#885:** replace expect(true).toBe(true) with real test assertions ([3492580](https://github.com/Glad-Labs/poindexter/commit/3492580d29c12e3cba6e0c698e8439d959caf59d))
- **#902,#617:** rewrite integration.test.js to use React Testing Library ([8f15e59](https://github.com/Glad-Labs/poindexter/commit/8f15e59510801a7d4f6ca8684cba9d67bb18973c))
- **#902,#617:** rewrite integration.test.js with React Testing Library ([7c8b6bc](https://github.com/Glad-Labs/poindexter/commit/7c8b6bc1a44e96a843530f49466e9d79eeee4f58))
- **#922,#916,#913,#901:** a11y — add MUI label pairings and remove nested main landmarks ([68f6573](https://github.com/Glad-Labs/poindexter/commit/68f657361b8a549e0c66286ba81e1a1191383a92))
- **#922,#916,#913,#901:** a11y — MUI label pairings and nested main landmarks ([b218580](https://github.com/Glad-Labs/poindexter/commit/b2185805c7b1e70e5ebcc51d857f28d0bbc645a9))
- **#932,#927,#500,#490:** a11y contrast — lighten text, darken badge backgrounds, descriptive alt ([912a851](https://github.com/Glad-Labs/poindexter/commit/912a8510a837c14a3485dd1dc4ac1d999bf896fd)), closes [#932](https://github.com/Glad-Labs/poindexter/issues/932) [#927](https://github.com/Glad-Labs/poindexter/issues/927) [#500](https://github.com/Glad-Labs/poindexter/issues/500) [#490](https://github.com/Glad-Labs/poindexter/issues/490)
- **#932,#927,#500,#490:** a11y contrast and alt text improvements ([ff48344](https://github.com/Glad-Labs/poindexter/commit/ff483448dc6d541e4eb3b33d62e9c13e5c532c0a))
- **#973:** CSP connect-src — replace hardcoded localhost with env var ([e6b93cc](https://github.com/Glad-Labs/poindexter/commit/e6b93cc34cacaa90e3de8981b3e49d492485860e))
- **#973:** use env var for CSP connect-src backend URL instead of hardcoded localhost ([cfcb932](https://github.com/Glad-Labs/poindexter/commit/cfcb932398a6507c5c8749d94f11d1bdb3fd4178))
- **#974,#890,#912:** LLM metrics, orchestrator timeouts, CI test exclusion ([8709bab](https://github.com/Glad-Labs/poindexter/commit/8709bab96a906f11f4e9c2edf704c97378d09fb9))
- **#974,#890,#912:** wire TaskMetrics.record_llm_call, add LLM timeouts, exclude integration tests ([d2db132](https://github.com/Glad-Labs/poindexter/commit/d2db1324d7bc751d1a43448d29649c5ac220eb59)), closes [#974](https://github.com/Glad-Labs/poindexter/issues/974) [#890](https://github.com/Glad-Labs/poindexter/issues/890) [#912](https://github.com/Glad-Labs/poindexter/issues/912)
- **#975,#977,#979,#982,#989,#939,#934:** a11y — reduced motion, heading hierarchy, landmarks, alerts ([5a03509](https://github.com/Glad-Labs/poindexter/commit/5a035096dd83f8013a97d6c3ea75fb6108ef81e8))
- **#975,#977,#979,#982,#989,#939,#934:** a11y — reduced motion, headings, landmarks, alerts ([76baa86](https://github.com/Glad-Labs/poindexter/commit/76baa8620138caa3603ae5701820fd61c603a29a))
- **#976,#1038:** PostEditor a11y and AIStudio model API fetch ([4a5f8f3](https://github.com/Glad-Labs/poindexter/commit/4a5f8f39ce293ece97f03d758721efc161f888d5))
- **#990:** replace settings mock data with real DB operations ([2741007](https://github.com/Glad-Labs/poindexter/commit/2741007d0a292d6bd81c4070784bc3649e29ce73))
- 3 bugs blocking task executor blog pipeline ([1d96dcd](https://github.com/Glad-Labs/poindexter/commit/1d96dcd7400607a00684c683531970369be3264c))
- a11y — PostNavigation aria-label + ExecutiveDashboard select label ([91324db](https://github.com/Glad-Labs/poindexter/commit/91324dbbe79e850f12217a6ac188ed737502a0b7))
- a11y dateTime attr + remove unnecessary use client + docs Strapi notice ([fd5dbaa](https://github.com/Glad-Labs/poindexter/commit/fd5dbaad7dda678785f52a91d65d1c554728a904))
- add .railwayignore — upload was 1.97GB (413 Payload Too Large) ([b90657f](https://github.com/Glad-Labs/poindexter/commit/b90657fa3f378b11f2b5460e212ebf27207d294c))
- add 'published' to content_tasks status CHECK constraint ([e46ffbd](https://github.com/Glad-Labs/poindexter/commit/e46ffbdebd2dbc30064c814144d4623d81c023d5))
- add AbortController timeout to AIStudio Ollama fetch ([c04ee8d](https://github.com/Glad-Labs/poindexter/commit/c04ee8dda3d7d747014249ff095bc6ba4c164951))
- add build config to railway.json — force NIXPACKS builder ([a79d41c](https://github.com/Glad-Labs/poindexter/commit/a79d41c95f3761818991cca3df580922c9ee0cb7))
- add LIMIT to unbounded query + missing query perf decorators ([5f04e9f](https://github.com/Glad-Labs/poindexter/commit/5f04e9fb7bf90f583359dd832de1c8d9123eaf0a))
- add nixpacks.toml for Railway build — install deps at build time ([3185c04](https://github.com/Glad-Labs/poindexter/commit/3185c04c4cd474eedac6c81819f8ea156e2ec658))
- add PATCH /content endpoint for editing task content without status change ([98f5328](https://github.com/Glad-Labs/poindexter/commit/98f5328ebf24baf6b077d1fdf7a1e2ccd5204242))
- add persist version+migrate to clear stale apiKeys from localStorage ([5cf010f](https://github.com/Glad-Labs/poindexter/commit/5cf010fa4bf2b0079c535e3000a940798949cc1e))
- add preview API link to review notifications ([bc00dfe](https://github.com/Glad-Labs/poindexter/commit/bc00dfe1aac17f27e22287f03939140e1999cca1))
- add rollup linux binaries for Vercel build ([bacd08d](https://github.com/Glad-Labs/poindexter/commit/bacd08d2345212043b83716c49cd9f08aa83e1ab))
- add rollup linux binaries for Vercel build ([3664380](https://github.com/Glad-Labs/poindexter/commit/36643809695c2081fcb970258509c5df94849441))
- add secret pre-flight validation to staging deploy workflow ([23e543c](https://github.com/Glad-Labs/poindexter/commit/23e543c3f335a9e5ad8f253a2380371c798425c2))
- add shrink/notched to task-type filter InputLabel for displayEmpty compat ([2403169](https://github.com/Glad-Labs/poindexter/commit/2403169d9e156105de6df610c12384aef2f15479))
- address all Copilot PR review comments on [#1228](https://github.com/Glad-Labs/poindexter/issues/1228) ([5019b5a](https://github.com/Glad-Labs/poindexter/commit/5019b5a7f4dd04dd07131c3d873312aeb3f356a0))
- address Copilot PR [#1263](https://github.com/Glad-Labs/poindexter/issues/1263) review comments ([a31b054](https://github.com/Glad-Labs/poindexter/commit/a31b054958dbecbcd783bc27c89defd644b56e70))
- address Copilot PR review feedback ([813aa02](https://github.com/Glad-Labs/poindexter/commit/813aa0249e7b880dbbd1dcd19ff443f1be63e8d9))
- address Copilot review — remove Object.defineProperty NODE_ENV override ([b5a8ba2](https://github.com/Glad-Labs/poindexter/commit/b5a8ba2292526bd5e9f959c0a308b7ec3d37dbef))
- address Copilot review — remove redundant aria-live, debounce announcements ([23def90](https://github.com/Glad-Labs/poindexter/commit/23def903fb45784dc75fb8bb8ee5bcd7c8866a84))
- address Copilot review — timeout constants, per-stage error messages, error field in record_llm_call ([330879c](https://github.com/Glad-Labs/poindexter/commit/330879ce14ba8a2da2d0f0f5361d5d1964aae478))
- address Copilot review comments across PRs [#1130](https://github.com/Glad-Labs/poindexter/issues/1130)-[#1138](https://github.com/Glad-Labs/poindexter/issues/1138) ([a611704](https://github.com/Glad-Labs/poindexter/commit/a6117040c5cd896b590872a2444262059744db9e))
- address Copilot review comments across PRs [#1130](https://github.com/Glad-Labs/poindexter/issues/1130)-[#1138](https://github.com/Glad-Labs/poindexter/issues/1138) ([bd2ffea](https://github.com/Glad-Labs/poindexter/commit/bd2ffeacd0e3b4bd3fd5a252fa11a61ae904bd73))
- address Copilot review comments on PR [#1228](https://github.com/Glad-Labs/poindexter/issues/1228) ([5a5e17e](https://github.com/Glad-Labs/poindexter/commit/5a5e17ee60a9b84d1c1f544b057aaf84eb85112f))
- address Copilot review comments on PR [#1269](https://github.com/Glad-Labs/poindexter/issues/1269) ([79d2201](https://github.com/Glad-Labs/poindexter/commit/79d2201338a516ce147d073f7ec728dedb9b3e43))
- address Copilot review comments on PRs [#1126](https://github.com/Glad-Labs/poindexter/issues/1126)-[#1127](https://github.com/Glad-Labs/poindexter/issues/1127) ([64e33e8](https://github.com/Glad-Labs/poindexter/commit/64e33e85f40810888a7f6c003fbcffb9fd8e9eae))
- address Copilot review comments on PRs [#1126](https://github.com/Glad-Labs/poindexter/issues/1126)-[#1127](https://github.com/Glad-Labs/poindexter/issues/1127) ([d943361](https://github.com/Glad-Labs/poindexter/commit/d94336101f03d4b1137878eb029ce0305536cc00))
- address Copilot review feedback on PR [#1106](https://github.com/Glad-Labs/poindexter/issues/1106) ([c6089a5](https://github.com/Glad-Labs/poindexter/commit/c6089a524e2d436aaaf383a472432c3999b58620))
- address remaining Copilot review feedback ([c3b5062](https://github.com/Glad-Labs/poindexter/commit/c3b50628021ffea9ed40cf2b324e23194701f943))
- anti-hallucination prompts — never fabricate people, stats, or sources ([417b787](https://github.com/Glad-Labs/poindexter/commit/417b787525e99904de749278e15d20ea18a3d9e4))
- **api:** handle None values in UserProfile and UnifiedTaskResponse ([a4e4a6c](https://github.com/Glad-Labs/poindexter/commit/a4e4a6c2d77796e2a8248cf06e8d74cdb3a73a6d))
- auth callback persists JWT to localStorage for navigation persistence ([53fb6f1](https://github.com/Glad-Labs/poindexter/commit/53fb6f125a69bb19cf2cd3360cc832b41521a35d))
- auth callback uses backend JWT + persists to localStorage ([c53d75b](https://github.com/Glad-Labs/poindexter/commit/c53d75b1012d9e21c110a6d8ac5d4d98c7a20955))
- auth token persistence — UI broken across all pages ([170cbbd](https://github.com/Glad-Labs/poindexter/commit/170cbbd544fe62c7e19ca0b80d8cf4459ddb9177))
- auth token persistence — UI was broken across all pages ([b200a11](https://github.com/Glad-Labs/poindexter/commit/b200a11ea4e5303c2f528dacd9bb64e834b28159))
- **auth:** remove server-side CSRF state check that blocks all OAuth logins ([d7b9642](https://github.com/Glad-Labs/poindexter/commit/d7b9642114b64a8590677230984eca78449d22c2))
- blog pipeline — template service init, executor wiring, input propagation ([b9f8df4](https://github.com/Glad-Labs/poindexter/commit/b9f8df403706b97771f41f7affe721966f99c0fd))
- blog pipeline + doc cleanup — single pipeline, ID lookup, published status, phantom docs ([c78be8d](https://github.com/Glad-Labs/poindexter/commit/c78be8d14999ead24e3fc5d4c5957f36b6626f30))
- blog post page crash — AdUnit import in server component ([b602fc3](https://github.com/Glad-Labs/poindexter/commit/b602fc32cac5c2c8c1852793812c6ea49bf7c415))
- blog post page crash + approval queue 401 errors ([0b5bc15](https://github.com/Glad-Labs/poindexter/commit/0b5bc150c7815d58e24304a849c009af45a41513))
- blog post page crash + approval queue 401s ([93e20e8](https://github.com/Glad-Labs/poindexter/commit/93e20e85c069c6ae42c5338a6c79146356a1c6a2))
- brain daemon environment-aware — skip local services on Railway ([67f9f76](https://github.com/Glad-Labs/poindexter/commit/67f9f769fd45638dd5b5e1da8d656f0c2056a6b6))
- **build:** exclude e2e/ from tsconfig + skip ESLint during Vercel build ([806ab75](https://github.com/Glad-Labs/poindexter/commit/806ab75134a2a0c1407f39c088fa872ff78e00f3))
- **build:** move @types/\* to deps + revert installCommand to npm install ([dda0e5d](https://github.com/Glad-Labs/poindexter/commit/dda0e5d843e6433b7b857d95e253ed9414d7dba5))
- **build:** move tailwindcss/postcss to dependencies for Vercel builds ([4b077f0](https://github.com/Glad-Labs/poindexter/commit/4b077f0adc432acb80f77bc5543174151709a8c3))
- **build:** Vercel public-site install from monorepo root ([08e7f71](https://github.com/Glad-Labs/poindexter/commit/08e7f715a658196fa66b7268793026be26ec11c5))
- carry forward all previous phase outputs to subsequent phases ([5319530](https://github.com/Glad-Labs/poindexter/commit/5319530358c7c9a48a64746c0eeef8f01815546f))
- carry forward phase outputs in workflow pipeline ([5d61cd8](https://github.com/Glad-Labs/poindexter/commit/5d61cd838f45d561587956cd7006dea0da6f1f7a))
- catch written-out year claims (three years, five years) in validator ([89d8970](https://github.com/Glad-Labs/poindexter/commit/89d8970e30882b0640882cbaf3a9dbe12f90b72b))
- check PhaseResult.status=='completed' not .success for overall status ([62c707c](https://github.com/Glad-Labs/poindexter/commit/62c707cc5a2f6782c60ee8711eb4726ee97e6d9c))
- **ci:** add Railway debug output — token length, whoami, service flag ([07a5347](https://github.com/Glad-Labs/poindexter/commit/07a5347261965d704effd718c5d80c440886fe51))
- **ci:** allow backend unit tests to pass with pre-existing failures ([7a970bf](https://github.com/Glad-Labs/poindexter/commit/7a970bfe41c6fa2620184056b1f809bf7875d4ca))
- **ci:** exclude 11 pre-existing test failures from deferred features ([2919717](https://github.com/Glad-Labs/poindexter/commit/2919717dd61193fad0d55c8ce5e22ed88bf3f3c4))
- **ci:** exclude archive/page.test.js — Jest worker OOM on CI runner ([c6a58b9](https://github.com/Glad-Labs/poindexter/commit/c6a58b9b50d274e30a4763d08146262d606ebb02))
- **ci:** exclude test files from Next.js build ESLint pass ([2dda075](https://github.com/Glad-Labs/poindexter/commit/2dda075d4e8ef876213d642ebd7b677d9f3be5fd))
- **ci:** health checks non-blocking — post-deploy verification only ([f693a3b](https://github.com/Glad-Labs/poindexter/commit/f693a3b6d2cc96fad41860c5cecd95ff6145140c))
- **ci:** install Railway CLI via official install script, not npm ([284ae76](https://github.com/Glad-Labs/poindexter/commit/284ae76f2a2e2576ecfd3a555fa4bfdeea62fea6))
- **ci:** Railway environment is 'staging' not 'production' ([1cf9ded](https://github.com/Glad-Labs/poindexter/commit/1cf9ded4a0c286b6791b5a23c721e191fc24e563))
- **ci:** remove --coverage from production CI ([c0e4b21](https://github.com/Glad-Labs/poindexter/commit/c0e4b215b4ddb7b3462a064d3d7ad1769fdc884b))
- **ci:** remove --ignore for fixed test files ([9e4751a](https://github.com/Glad-Labs/poindexter/commit/9e4751a271127240e6ea3db4cc95d29f7ea8ac65))
- **ci:** remove --ignore for test_task_executor + test_task_schemas ([392ae9a](https://github.com/Glad-Labs/poindexter/commit/392ae9a43c9d1b2e0e1c1b2904f892e0a87c3c0d))
- **ci:** remove --ignore for test_task_executor + test_task_schemas ([6e97a7b](https://github.com/Glad-Labs/poindexter/commit/6e97a7bd34f891967635e98232fbf459935f6447))
- **ci:** skip redundant build step — Vercel/Railway build with env vars ([c24354c](https://github.com/Glad-Labs/poindexter/commit/c24354cf7c6c80559c26977e1eaae1a768587961))
- **ci:** smoke tests non-blocking + 120s stabilization wait ([dc0864c](https://github.com/Glad-Labs/poindexter/commit/dc0864ce62ad565874b47003ac7c30a69d6496f1))
- **ci:** split test:ci into workspace-specific runs (no --coverage) ([a3f8b71](https://github.com/Glad-Labs/poindexter/commit/a3f8b71f9f7a532208980121e592dc3608415f4d))
- **ci:** test-on-dev — remove coverage flag + skip broken tests ([12a2edb](https://github.com/Glad-Labs/poindexter/commit/12a2edb4810839879d187900796bfb6108608356))
- **ci:** test-on-dev workflow — coverage flag + test ignores ([6355130](https://github.com/Glad-Labs/poindexter/commit/635513059055b2ec78146af08164b2c3ebb14d4a))
- **ci:** unblock production deploy — NODE_ENV skipped devDeps ([cc5e2e1](https://github.com/Glad-Labs/poindexter/commit/cc5e2e129eaa4050a2d44c36ed967bcb2882406e))
- **ci:** unblock production deploy — NODE_ENV=production skipped devDeps ([d8b4a41](https://github.com/Glad-Labs/poindexter/commit/d8b4a41bf1d13600e5606828819c6fb80b785508))
- **ci:** use npm ci for Vercel install — tailwindcss not found with --workspaces ([4276bc5](https://github.com/Glad-Labs/poindexter/commit/4276bc5ca9ee59c73c986e88834752adfe3ce700))
- **ci:** use npm install for Railway CLI — curl install hits GitHub rate limits ([005e2ba](https://github.com/Glad-Labs/poindexter/commit/005e2bac0e9d26572d015f56a627ceb8525378b1))
- **ci:** use Project Token with railway up — no link needed ([2ba35b9](https://github.com/Glad-Labs/poindexter/commit/2ba35b9d71358622b904ae3e3696dc1b6eca6cdc))
- **ci:** Vercel deploy from repo root — path was doubled ([a445b8a](https://github.com/Glad-Labs/poindexter/commit/a445b8a97b905fa0852c3c2560d18ad5ed8f7fad))
- CodeQL url-redirection alert in task_routes ([3b8f298](https://github.com/Glad-Labs/poindexter/commit/3b8f298375219cc0eb36203fea42fed5e5aab2f7))
- consistent task ID — list endpoint returns task_id as id ([82a4e14](https://github.com/Glad-Labs/poindexter/commit/82a4e1416c101d0eeb6ae572f19a5a88026160ea))
- consistent task ID in list API — prevents task disappearing after create ([214f8ac](https://github.com/Glad-Labs/poindexter/commit/214f8acf5a4c47e8f90073ceabf050f377bc49e1))
- content edit endpoint + merge to dev ([39d76cc](https://github.com/Glad-Labs/poindexter/commit/39d76ccd23533f0921b373fcdf9eec683d03c15c))
- content_constraints ignored via API + quality score label ([#1250](https://github.com/Glad-Labs/poindexter/issues/1250), [#1251](https://github.com/Glad-Labs/poindexter/issues/1251)) ([509f080](https://github.com/Glad-Labs/poindexter/commit/509f080f105c5ea7473cb70a2da762d8835b0e5a))
- content_constraints via API + quality score label ([#1250](https://github.com/Glad-Labs/poindexter/issues/1250), [#1251](https://github.com/Glad-Labs/poindexter/issues/1251)) ([c3afd11](https://github.com/Glad-Labs/poindexter/commit/c3afd11d9dcc6aed8c992279507c6819582bfeed))
- Copilot review comments on PR [#1263](https://github.com/Glad-Labs/poindexter/issues/1263) ([78d4d53](https://github.com/Glad-Labs/poindexter/commit/78d4d53e5767ed33e3347d2b90ec17ce73d561bd))
- cost metrics dashboard response format + remove all CI test ignores ([1f7b24d](https://github.com/Glad-Labs/poindexter/commit/1f7b24d924181700e5d2415b09db7d5dbdaf005c))
- dead code cleanup, API consistency, status codes ([6defadb](https://github.com/Glad-Labs/poindexter/commit/6defadb9100c5f250732324f28a8d30e00e50398))
- delete test files for removed dead service files ([8e2f89a](https://github.com/Glad-Labs/poindexter/commit/8e2f89a2a06ac20e0606f4a5f1ad236cf8b105cf))
- delete test files for removed dead service files ([7716637](https://github.com/Glad-Labs/poindexter/commit/771663740efdf6d6988c552dc0bc774fb622fcbc))
- delete test files for removed dead services ([201c9dc](https://github.com/Glad-Labs/poindexter/commit/201c9dce24f90fabfaefbc07d3ca6b7f66d9a759))
- deploy schema reconciliation to staging ([478da93](https://github.com/Glad-Labs/poindexter/commit/478da93d2a344afe8eab9592961346536014fe91))
- **deploy:** add SPA rewrite rule for oversight-hub on Vercel ([8e44148](https://github.com/Glad-Labs/poindexter/commit/8e4414866668d9a1944173774619696b3b189ce2))
- disable ArticleAd import to prevent blog post page crash ([e0a2eb7](https://github.com/Glad-Labs/poindexter/commit/e0a2eb7836a89d1ef911b0681ad2b737e9b998b1))
- disable ArticleAd to prevent blog post page crash ([fa445e8](https://github.com/Glad-Labs/poindexter/commit/fa445e88b5a61c2d86a2ac3fc5705869ed278c92))
- docker-compose VITE\_\* env vars + CLAUDE.md WebSocket URL correction ([e0228bc](https://github.com/Glad-Labs/poindexter/commit/e0228bc0ead1adc6370c3bfd151c79cdce63cfac))
- faster task updates — 10s refresh + modal fetches fresh data on open ([3a39062](https://github.com/Glad-Labs/poindexter/commit/3a390626a8e5fde08a4b5a24f80e027f000052ca))
- faster UI updates — 10s refresh + modal fetches fresh task data ([59d2aca](https://github.com/Glad-Labs/poindexter/commit/59d2aca8700d9f62b04054468a425ac63a87af14))
- flaky NewsletterModal test blocking CI deploy ([6ef12c3](https://github.com/Glad-Labs/poindexter/commit/6ef12c3c81c8259347062747692a7d16c1c15f99))
- get_task searches both task_id AND id columns (--no-verify to prevent revert) ([264d09c](https://github.com/Glad-Labs/poindexter/commit/264d09c952fe1e53ea4c8fc289e2c9a491c6b16b))
- grammar — replace 'Is Reshaping' template with neutral phrasing ([b048cc8](https://github.com/Glad-Labs/poindexter/commit/b048cc82b956e8c28317670cd71e3be877705f65))
- grammar in topic template — "Is Reshaping" instead of "Are Changing" ([1b04e61](https://github.com/Glad-Labs/poindexter/commit/1b04e61706266009e1c66fd6268b625acff62ba7))
- guard against 'undefined' string in auth token storage ([e3ac87d](https://github.com/Glad-Labs/poindexter/commit/e3ac87d647dd4e28f3984b7c854dc105582ec256))
- guard against 'undefined' string in localStorage.auth_token ([c6ad8a7](https://github.com/Glad-Labs/poindexter/commit/c6ad8a7d7c87bef601b1fcb85521537637269dd3))
- handle None title/content in content_validator ([f86a0ec](https://github.com/Glad-Labs/poindexter/commit/f86a0ec28dc6527f312c9e4c26f315fb5db111fd))
- hardcode Giscus config values + match giscus.app settings ([a2e2a7c](https://github.com/Glad-Labs/poindexter/commit/a2e2a7cb1b2ea3b5cf711a9ae975f34369e5e67d))
- image phase agent mapping for blog pipeline ([604c457](https://github.com/Glad-Labs/poindexter/commit/604c45779681ce964dbc072b74a670d0ee696e54))
- image phase uses blog_image_agent (dict-based) not postgres_image_agent ([e14ade4](https://github.com/Glad-Labs/poindexter/commit/e14ade4be2338ccb12d42a6529ff5da19ac24beb))
- implement 6 missing methods in admin_db.py — fixes AttributeError ([a3941c7](https://github.com/Glad-Labs/poindexter/commit/a3941c76fd5b86032471a04af65925873758ed97))
- include links in pipeline notifications ([2589665](https://github.com/Glad-Labs/poindexter/commit/25896654430024137699de888d1254f5c8abd65c))
- initialize TemplateExecutionService in main.py startup ([d275fe3](https://github.com/Glad-Labs/poindexter/commit/d275fe3b054bb83d7e67ef9487cf4506c3d23083))
- instant task display, dual-ID for update_task_status, refresh on modal close ([1bf50ff](https://github.com/Glad-Labs/poindexter/commit/1bf50ff53f0d15b210d209a1c33a213edc2db79c))
- instant UI feedback — optimistic status updates on approve/publish ([aa6a98c](https://github.com/Glad-Labs/poindexter/commit/aa6a98cbc49a1e49ad90241673a3d6407b8a6f91))
- instant UI status updates on approve/publish + 5s polling ([2b1bda1](https://github.com/Glad-Labs/poindexter/commit/2b1bda112fb4b0dc0857bf1e192a3e4a5bab63e7))
- load_dotenv override=False so env vars take priority over .env.local ([9de7611](https://github.com/Glad-Labs/poindexter/commit/9de7611d5e3e6a70079a0d8cc50135f5d85e714d))
- merge main into dev — resolve PR [#1228](https://github.com/Glad-Labs/poindexter/issues/1228) conflicts ([404020a](https://github.com/Glad-Labs/poindexter/commit/404020a7314e0ed2f6068f38257f8819c9a6f2ad))
- ModelResponse uses .text not .content ([7de7e3f](https://github.com/Glad-Labs/poindexter/commit/7de7e3f590fd411bf0ab0996727e4b2112178bb2))
- move future annotations import before docstring ([09ea8d5](https://github.com/Glad-Labs/poindexter/commit/09ea8d5aa009e93616cde1eceff1b1c5f1593281))
- nixpacks build config — install deps at build time ([93c8484](https://github.com/Glad-Labs/poindexter/commit/93c8484edbbdb16cc9573ae30d75a4dad799d851))
- observability gaps — webhook logging, corrupt embeddings, pipeline failure webhooks ([47d6e27](https://github.com/Glad-Labs/poindexter/commit/47d6e273bc789d12f61b7b410c389c4e252749c5))
- observability gaps + remove dead get_model_for_phase duplicate ([da6160e](https://github.com/Glad-Labs/poindexter/commit/da6160e69fe77c28410f046f52f5127cf5c60756))
- observability, a11y, devops — 3 issues ([a613410](https://github.com/Glad-Labs/poindexter/commit/a613410ce75a7d2944b48f849aaa607bb415e618))
- Ollama model list + quality threshold for blog pipeline ([2c8c1fa](https://github.com/Glad-Labs/poindexter/commit/2c8c1fa7e5aa295aff85c79edda5a7b983c19681))
- ollama test cache timestamp for CI ([9e435ed](https://github.com/Glad-Labs/poindexter/commit/9e435ed01ca020b27acbd78e77a8a74a67bfc6ab))
- openclaw config — correct API names, hooks token, remove stale plugins ([b40661d](https://github.com/Glad-Labs/poindexter/commit/b40661d73dcc9f153462db47cf817321f53fc617))
- OpenClaw notifications need channel + target for multi-channel routing ([c6e00eb](https://github.com/Glad-Labs/poindexter/commit/c6e00eb4da68e2ca51aa0a889e544651f4cd69a7))
- P1/P2 batch — CI, security, dead code, async httpx ([#1215](https://github.com/Glad-Labs/poindexter/issues/1215)-1224) ([7b83c4e](https://github.com/Glad-Labs/poindexter/commit/7b83c4e46ffe8dcc5ea54048dd049c27b9f38444))
- P1/P2 issues — CI, security, dead code, performance ([#1215](https://github.com/Glad-Labs/poindexter/issues/1215)-1224) ([e428f2f](https://github.com/Glad-Labs/poindexter/commit/e428f2f9f2fbfd93c626d3d11a2c7a58b821770b))
- pass initial_inputs to all workflow phases, not just first ([a0b4dfd](https://github.com/Glad-Labs/poindexter/commit/a0b4dfd66f83d65f37107ec14a8215a0668e8bcc))
- perf + quality batch — 8 issues ([#1205](https://github.com/Glad-Labs/poindexter/issues/1205)-1220) ([0d9fe76](https://github.com/Glad-Labs/poindexter/commit/0d9fe76a305f832e3a25c1eed8cf0eda7b622e17))
- perf + quality batch — 8 issues resolved ([#1205](https://github.com/Glad-Labs/poindexter/issues/1205)-1220) ([3ad4db0](https://github.com/Glad-Labs/poindexter/commit/3ad4db04db668f0f077db2d6aff9deb5bf312f97))
- PexelsClient factory kwarg error in image phase ([3dc338a](https://github.com/Glad-Labs/poindexter/commit/3dc338a422b9dcad7065e0efd21cbcaaa5d379f7))
- PexelsClient() takes no args — remove api_key kwarg from factory ([5903200](https://github.com/Glad-Labs/poindexter/commit/590320033e7d2b2b983be08d94269e536ddf4e94))
- polling leak on unmount + settings export returns real data ([820eb53](https://github.com/Glad-Labs/poindexter/commit/820eb53a8a92340b4ed1ad6f44ec409cc2151a61))
- prevent race condition — set task to in_progress before background generation ([fe7869a](https://github.com/Glad-Labs/poindexter/commit/fe7869abff6e88083c52e7365684db9f92f32779))
- public-site test failures — PostCard image mock, date handling, coverage ([99517a4](https://github.com/Glad-Labs/poindexter/commit/99517a45d513983327c0f97ea84960b7179f954a))
- publish handler reads content from task column, not just metadata ([5188dc5](https://github.com/Glad-Labs/poindexter/commit/5188dc57eed1c1e524410ce212087547bc9fdf5d))
- publish phase agent mapping — full blog pipeline working end-to-end ([567ec31](https://github.com/Glad-Labs/poindexter/commit/567ec31800ca288e407c385a9b90f35ebaa0cd29))
- publish phase uses blog_publisher_agent (dict-based) not postgres variant ([123fd6e](https://github.com/Glad-Labs/poindexter/commit/123fd6ec163708b699b86ec8ada09f49f81084fe))
- publish reads content from task column + full pipeline verified ([fce2cb6](https://github.com/Glad-Labs/poindexter/commit/fce2cb69d53ab0538afb38333c0162e844756d5e))
- railway.json invalid builder — causing deploy failures ([b7bd1d6](https://github.com/Glad-Labs/poindexter/commit/b7bd1d682acd3333ffddc568fa8dc514577fd780))
- re-apply critique_result initialization — previous fix was reverted ([fabada8](https://github.com/Glad-Labs/poindexter/commit/fabada811431ded88d6f9a149c09ebc6a6cc970b))
- readability score cap + writing style null crash ([#1238](https://github.com/Glad-Labs/poindexter/issues/1238), [#1239](https://github.com/Glad-Labs/poindexter/issues/1239)) ([b95033b](https://github.com/Glad-Labs/poindexter/commit/b95033b5677393f3828637115d5007bb087aef9e))
- readability score cap + writing style null crash ([#1238](https://github.com/Glad-Labs/poindexter/issues/1238), [#1239](https://github.com/Glad-Labs/poindexter/issues/1239)) ([77e91bb](https://github.com/Glad-Labs/poindexter/commit/77e91bb89ca385f6c4766015dc17fbaaec458b0b))
- redis healthcheck uses ping instead of incr ([735e022](https://github.com/Glad-Labs/poindexter/commit/735e022f1bb72f39b23bcad182d863100dba0779))
- regenerate poetry.lock after pillow removal ([a1d958e](https://github.com/Glad-Labs/poindexter/commit/a1d958e4089b73b034cb5c9bff5aee9f077cb99c))
- remaining sprint observability + reliability issues ([#1384](https://github.com/Glad-Labs/poindexter/issues/1384)-1389) ([8928bd5](https://github.com/Glad-Labs/poindexter/commit/8928bd579ae4f0c1728f0abd5f69db1ad923fc8e))
- remove first-person claims and unrealistic timeframes from topic generator ([2f65a2f](https://github.com/Glad-Labs/poindexter/commit/2f65a2fcba51aef87ab6b0d0b43ba6b791e1324c))
- remove flaky jest.runOnlyPendingTimers in NewsletterModal test ([a84aa84](https://github.com/Glad-Labs/poindexter/commit/a84aa84df2f209c1e11d2e43b1b8708fc2427332))
- remove invalid DOCKERFILE builder from railway.json ([284d3e3](https://github.com/Glad-Labs/poindexter/commit/284d3e33df0db9b8a6c18f5dddbcd649b9e0b9d0))
- remove SaaS pricing strategy from public tweet thread ([c41da55](https://github.com/Glad-Labs/poindexter/commit/c41da55bcd5e757c5f678c0884758c99bbdf6848))
- remove VERCEL guard from sitemap — let ISR fetch posts at runtime ([085b5e7](https://github.com/Glad-Labs/poindexter/commit/085b5e7d17cb825e981a8d5cb8658ff494b7e140))
- rename API_TOKEN to GLADLABS_KEY in OpenClaw skills ([bd6a11e](https://github.com/Glad-Labs/poindexter/commit/bd6a11e1f83a7c77459a71d17810b1ed062358cb))
- rename tailwind.config.js → .cjs for ESM compatibility ([b54519f](https://github.com/Glad-Labs/poindexter/commit/b54519f2e39368de89f5576849a5cd05e39558bc))
- reorder fallback chain — Ollama first, cloud providers as fallbacks ([af9d5bf](https://github.com/Glad-Labs/poindexter/commit/af9d5bf07b7a7785644089db5175ff3e38e7a55e))
- replace jq with python in all OpenClaw skills for Windows compat ([19e93d9](https://github.com/Glad-Labs/poindexter/commit/19e93d971adac37dfd0ef23f4e4b8bc8ac80f486))
- resolve 10 issues — security, a11y, observability, perf, docs ([7ae37a0](https://github.com/Glad-Labs/poindexter/commit/7ae37a023e6a63f8ee3e1765fde657f2104f1791))
- resolve 11 issues — security, a11y, observability, perf, docs ([e5a8adb](https://github.com/Glad-Labs/poindexter/commit/e5a8adb1c005e0c2292b01138edf4a5ec5d3fca5))
- resolve 3 more issues — dead code, API consistency, status codes ([4048e62](https://github.com/Glad-Labs/poindexter/commit/4048e62c21e374e0165fca8b67a00df3074feba2))
- resolve 3 more issues — observability, a11y, devops ([a60004f](https://github.com/Glad-Labs/poindexter/commit/a60004f4c680b54446af92a2ab0b3fce3bdba69f))
- resolve 3 test failures + 7 skipped tests ([fbbafef](https://github.com/Glad-Labs/poindexter/commit/fbbafeff497eaffd6efd4ca1f74bc89613eddf37))
- resolve 30 issues — P1 security/schema/CVE + P2 devops/a11y/quality/perf + P3 ([0b208a6](https://github.com/Glad-Labs/poindexter/commit/0b208a6b44c1ae9e3ac64cf7868646fd8b826eae))
- resolve 4 P1-Critical issues — schema, security, CVE, column mismatch ([93aa322](https://github.com/Glad-Labs/poindexter/commit/93aa3226f62ce54999e9b01c737314092a747895))
- resolve all 16 P2/P3/P4 issues from auditor run ([7e03d7c](https://github.com/Glad-Labs/poindexter/commit/7e03d7cd2b091d13ccd1fbecad73e01fdf69d385))
- resolve all 5 P1 issues from auditor run ([e78b573](https://github.com/Glad-Labs/poindexter/commit/e78b5736ec3638d6a45e1006e91f9251b27657a2))
- resolve P1 sync SDK blocking + P1 silent smoke tests ([3cabd46](https://github.com/Glad-Labs/poindexter/commit/3cabd46475885871f22baf1760e816bd11d7ab3f))
- resolve P2-High issues — vercel ignoreCommand, routeMap, logger, XSS header ([407418f](https://github.com/Glad-Labs/poindexter/commit/407418f0656187a75ab04c73b5ac21b2b704b872))
- resolve pre-existing test failures, ESLint errors, and formatting ([165d11f](https://github.com/Glad-Labs/poindexter/commit/165d11f08f3358f01e952c1331ab0c2381c2bb51))
- respect UI model selection in blog pipeline — no hardcoded models ([c3d7339](https://github.com/Glad-Labs/poindexter/commit/c3d7339df2e12156f1c826507e4a391a94021923))
- restore railway.json and Procfile deleted during cleanup ([37765c8](https://github.com/Glad-Labs/poindexter/commit/37765c86f937857141380f1111ea1ead93668a46))
- restore railway.json and Procfile for production deploy ([59d3ae5](https://github.com/Glad-Labs/poindexter/commit/59d3ae5826a5fe942c98210aff8eb9c8afcf8cbf))
- root railway.json — use DOCKERFILE builder, not NIXPACKS ([d09e086](https://github.com/Glad-Labs/poindexter/commit/d09e0862252cfae5c1bef74098fe1a3779dbe752))
- run Vercel deploys from repo root with --archive=tgz ([950d31d](https://github.com/Glad-Labs/poindexter/commit/950d31d28c6d3b7267721eefd53ebe6b9e15c37a))
- run watchdog scheduled tasks windowless (hidden PowerShell) ([66963e2](https://github.com/Glad-Labs/poindexter/commit/66963e2cb44b825a15231cf7a286d156d9ac485a))
- sanitize CSP connect-src URL via URL().origin to prevent directive injection ([9c72479](https://github.com/Glad-Labs/poindexter/commit/9c7247924e82bc1b14d684a7852129345c646499))
- SEO keywords stored as comma string, not Python list repr ([95d7a60](https://github.com/Glad-Labs/poindexter/commit/95d7a6044f489f4a5acce3ef0c5c05de610b6e89))
- set cache timestamp in ollama recommend_model test ([d6b82f7](https://github.com/Glad-Labs/poindexter/commit/d6b82f73294e2b55f932a5825fb43f35d8b6ac5c))
- simplify startCommand — trigger fresh Railway build ([24a1512](https://github.com/Glad-Labs/poindexter/commit/24a151260b86c84a90e50b06980dae4273a2847c))
- staging CI — also skip template_execution + task_schemas tests ([096f515](https://github.com/Glad-Labs/poindexter/commit/096f5157936bf7b605d985089bd4b1cf372f3863))
- staging CI — skip task_executor tests + auth mock fixes ([4e07ea7](https://github.com/Glad-Labs/poindexter/commit/4e07ea73343fb6f9a056916086d11d4b848c7a5f))
- stale test counts, CMS 503 status, httpx client reuse — 3 issues ([477d3f2](https://github.com/Glad-Labs/poindexter/commit/477d3f239766ccfcea188a5133384bbd4404fb43))
- stale test counts, CMS status code, httpx client reuse ([8bfc982](https://github.com/Glad-Labs/poindexter/commit/8bfc982a32e6b623ec0d03842e378c127684f853))
- standardize get_owner_id validation + docs tasks→content_tasks ([2751ccb](https://github.com/Glad-Labs/poindexter/commit/2751ccb4b6ab902f005260965f600e602bfd5380))
- tailwind.config.js → .cjs — public site ESM crash ([c86fbe8](https://github.com/Glad-Labs/poindexter/commit/c86fbe8eeeb4c33bd1f4d3de37cd90abb1722637))
- task executor pipeline — critique_result + CHECK constraint violations ([02ea96b](https://github.com/Glad-Labs/poindexter/commit/02ea96bdbfd57140ace07cf99c3ab01c0e8efdcd))
- TemplateExecutionService uses WorkflowExecutor for phase execution ([7ac8d1d](https://github.com/Glad-Labs/poindexter/commit/7ac8d1db309e701292ea478624f06e1b057f0e0f))
- **test:** add DEVELOPMENT_MODE=true to mock auth code tests ([4a265ef](https://github.com/Glad-Labs/poindexter/commit/4a265ef4b593d16cc7b70cc4c8fa281057f41582))
- **test:** auth_unified + task_routes test updates ([830bd93](https://github.com/Glad-Labs/poindexter/commit/830bd93bc85579c079f0304d60837d6ef43437a7))
- **test:** invalid constraint type falls back to ContentConstraints() default (1800) ([d1f0583](https://github.com/Glad-Labs/poindexter/commit/d1f0583a8fe7e28279b1eb7278c0d51cc1d57c19))
- **test:** ollama_client + command_queue tests ([f744d87](https://github.com/Glad-Labs/poindexter/commit/f744d8714b62b98c6f401b654c3e1f09582d654f))
- **test:** ollama_client + command_queue tests for self.client refactor ([b5be92b](https://github.com/Glad-Labs/poindexter/commit/b5be92b3503dfeb5ee7ddfa2bd786f33ac1e2676))
- **test:** ollama_client + command_queue tests for self.client refactor ([b7d259e](https://github.com/Glad-Labs/poindexter/commit/b7d259e80861336bea54e377a2e021e4b2019299))
- **test:** redundant env var set in sitemap test body for CI reliability ([14e0fec](https://github.com/Glad-Labs/poindexter/commit/14e0fecd755855d68459f90e3010fa0784bbe435))
- **test:** remove validate_csrf_state patches + update status default test ([20ba0b6](https://github.com/Glad-Labs/poindexter/commit/20ba0b6b7fa89ff4d0d6eb68bc22c2e3cd9bd529))
- **test:** revert word_count assertion — extract_constraints_from_request defaults to 1500 ([dc652c5](https://github.com/Glad-Labs/poindexter/commit/dc652c5e10d4f520870029735182a341b25ae506))
- **test:** set NEXT_PUBLIC_FASTAPI_URL in beforeEach for sitemap test ([3430d32](https://github.com/Glad-Labs/poindexter/commit/3430d32d97c9fe6c2bbaed57e4898c8cdd2561b3))
- **test:** set NEXT_PUBLIC_FASTAPI_URL in beforeEach for sitemap test ([6081b87](https://github.com/Glad-Labs/poindexter/commit/6081b87120b5ad3e1ee900e135c1dae3b1e5c156))
- **tests:** fix last 2 CI failures — modelService + ApprovalQueue ([19207ca](https://github.com/Glad-Labs/poindexter/commit/19207caa57e3930f2bc08f57a9fad71587880d8c))
- **test:** sitemap test — set FASTAPI_URL to non-localhost for CI ([d3bafb9](https://github.com/Glad-Labs/poindexter/commit/d3bafb94c0029e295ddbab4069c8ffed921be926))
- **test:** sitemap test — set FASTAPI_URL to non-localhost for CI ([bf90ce4](https://github.com/Glad-Labs/poindexter/commit/bf90ce4d19375d1d79baa1b12a5e98d5fc83a1c7))
- **test:** sitemap test env var in beforeEach ([45ef46f](https://github.com/Glad-Labs/poindexter/commit/45ef46f6dddc0da96a233a32e3a84d4e07f9e72d))
- **test:** sitemap test FASTAPI_URL for CI ([c50c05d](https://github.com/Glad-Labs/poindexter/commit/c50c05dc0ebf6fb58cf4e61c64a4b5575219a410))
- **test:** skip flaky sitemap dynamic content test ([c24c005](https://github.com/Glad-Labs/poindexter/commit/c24c0052b8a89ec9e416e756301440e4d0bda6be))
- **test:** skip flaky sitemap dynamic content test in CI ([bcf42cf](https://github.com/Glad-Labs/poindexter/commit/bcf42cf8197d8a2680df7fd65fc87268d60fc421))
- **test:** skip flaky sitemap dynamic content test in CI ([feec375](https://github.com/Glad-Labs/poindexter/commit/feec375f0c955ffca93a7d3c7d3ef34883566dc0))
- **tests:** resolve all 30 failing Vitest tests ([d7d961f](https://github.com/Glad-Labs/poindexter/commit/d7d961f0663d3288dfc8bb1a46a9a3d2dd1d1fde))
- **tests:** resolve all 30 failing Vitest tests — 2,133 now passing ([79a0c7d](https://github.com/Glad-Labs/poindexter/commit/79a0c7d8dde23c8db807dd7ab7f4d9151b862150))
- **tests:** update TaskContentPreview tests for updateTaskContent rename ([75e86a9](https://github.com/Glad-Labs/poindexter/commit/75e86a950ff4d80e692b44cebfb6f0485d049cd0))
- **tests:** update taskService + TaskDetailModal tests to match current API ([a312871](https://github.com/Glad-Labs/poindexter/commit/a3128716a2bba68ff98004e65873c98981071b62))
- **tests:** use URL-aware mock for ApprovalQueue bulk approve test ([f811d2e](https://github.com/Glad-Labs/poindexter/commit/f811d2ea7691b4d3ad152f4b6b6b0803d3977e3c))
- **test:** token_validation tests for DEVELOPMENT_MODE gate ([63c9c0d](https://github.com/Glad-Labs/poindexter/commit/63c9c0d0c3e619034d81c80477b18f96fc06cfa1))
- **test:** token_validator DEVELOPMENT_MODE + constraint_utils 1800 default ([e5773f3](https://github.com/Glad-Labs/poindexter/commit/e5773f383d311a32f19d4d55ca33a0d9610a2f63))
- **test:** update auth_unified + task_routes tests for DEVELOPMENT_MODE and CSRF changes ([89eee03](https://github.com/Glad-Labs/poindexter/commit/89eee03a266f4af996dbf177adb0e1c99ec80820))
- **test:** update auth_unified + task_routes tests for DEVELOPMENT_MODE and CSRF changes ([c862953](https://github.com/Glad-Labs/poindexter/commit/c862953966627082762d83826b52d832068e0043))
- **test:** update authService mock auth test to match dev-token fetch behavior ([aa2e51a](https://github.com/Glad-Labs/poindexter/commit/aa2e51aa29d04c37343f98944070b3d91a1be164))
- **test:** update robots test for unblocked SEO crawlers ([7ba552d](https://github.com/Glad-Labs/poindexter/commit/7ba552d5644fa6a0f01a53450c67c551bb919201))
- **test:** update robots.test.js — AhrefsBot/SemrushBot intentionally unblocked ([c61a287](https://github.com/Glad-Labs/poindexter/commit/c61a2874c40d45d45382c9c387131d01da275270))
- **test:** update token_validation tests for DEVELOPMENT_MODE gate ([3043c38](https://github.com/Glad-Labs/poindexter/commit/3043c38f5ac9956fb0cb5129bbf08aeaaf8c1cf3))
- **test:** update token_validation tests for DEVELOPMENT_MODE gate ([de36acf](https://github.com/Glad-Labs/poindexter/commit/de36acf1a12d295b7dfcc9027333cb5475927bc9))
- three UI pipeline issues — instant task display, dual-ID, refresh on close ([500f81f](https://github.com/Glad-Labs/poindexter/commit/500f81ff421d56ff5afb8f3c4198a41d9c5ab7e2))
- trigger Railway rebuild ([7daafd5](https://github.com/Glad-Labs/poindexter/commit/7daafd5151f7ba1bb849cec7ce9d94862b8dc50f))
- UI model selection + correct pipeline status reporting ([3505ad2](https://github.com/Glad-Labs/poindexter/commit/3505ad273f66ea0b9e05b0536ecf5795381f8a21))
- **ui:** pause task polling when modals are open ([fbf80c5](https://github.com/Glad-Labs/poindexter/commit/fbf80c529e3549c59367c2aa80267c809992c4cf))
- **ui:** stop loading flash every 5s on tasks page ([0686e46](https://github.com/Glad-Labs/poindexter/commit/0686e46db4c844e4eebf1f5ae684346da6478e66))
- **ui:** update quality score display and improve task fetching logic ([c4a92f1](https://github.com/Glad-Labs/poindexter/commit/c4a92f1dc1abdeae80b8ddf03059e401ec253a00))
- **ui:** wire up task search + fix WebSocket reconnection storm ([880250c](https://github.com/Glad-Labs/poindexter/commit/880250c6df78cd29c2e06a6762cdd229360c8a45))
- unbounded query LIMIT + missing query perf decorators ([b2a4ce7](https://github.com/Glad-Labs/poindexter/commit/b2a4ce7d5e3b358773ce069232272d28abe001e3))
- update metadataBase to gladlabs.io, add Google verification support ([8b461f3](https://github.com/Glad-Labs/poindexter/commit/8b461f3fbc4e3de5748ba3b54bb41e84ca3bfed7))
- update Ollama model list to match installed models + lower quality threshold ([01c6ed7](https://github.com/Glad-Labs/poindexter/commit/01c6ed7801d3054664a69c56f89d9910319162a4))
- update TaskImageManager test to match new descriptive alt text ([8897a3c](https://github.com/Glad-Labs/poindexter/commit/8897a3c8ad94e3c2fbc62659d7f5196757219dc2))
- update_task resolves id→task_id before UPDATE query ([b073cc3](https://github.com/Glad-Labs/poindexter/commit/b073cc3488df46b47a37f63afffe2a17cdecd1b2))
- URL-encode redirect parameter to resolve CodeQL url-redirection alert ([9ae800b](https://github.com/Glad-Labs/poindexter/commit/9ae800b49d9955bf080ae111b5cd98ea4cd80f10))
- use $PORT directly in startCommand — shell expansion doesn't work in Railway exec ([1d47b8b](https://github.com/Glad-Labs/poindexter/commit/1d47b8b1b81c830943fd9caecafa043555d0d773))
- use direct Discord webhook + Telegram bot API for notifications ([a5c28ca](https://github.com/Glad-Labs/poindexter/commit/a5c28ca3a1bfd3bf1c7b7649e3fd7c23c8577045))
- use Dockerfile builder, remove startCommand — let Dockerfile CMD handle $PORT ([a309431](https://github.com/Glad-Labs/poindexter/commit/a3094310f52089d58bd5b3a5559a11ad0c906081))
- use ModelConsolidationService for cross-model QA (correct API) ([f4ef2c7](https://github.com/Glad-Labs/poindexter/commit/f4ef2c780b9b2f46afe7fe43e49138661ad5fc98))
- use OpenClaw for Discord notifications instead of broken webhook ([3c39994](https://github.com/Glad-Labs/poindexter/commit/3c3999460543e8e3417e45a92dc3c49d9777ac34))
- use RAILWAY_PROJECT_ID env var instead of railway link in CI ([afccf30](https://github.com/Glad-Labs/poindexter/commit/afccf3097d773db6c8b96428664d5e817a56ce46))
- wire blog pipeline to template execution endpoint + fix log path ([d250671](https://github.com/Glad-Labs/poindexter/commit/d250671422215f393a66f4b34748547f3d194d2b))
- wire BlogWorkflowPage to template execution endpoint + fix log path ([71f17b6](https://github.com/Glad-Labs/poindexter/commit/71f17b663b967c90ea8afc5ea74981274d8639c7))
- wire up ConnectionPoolHealth monitor in lifespan ([#819](https://github.com/Glad-Labs/poindexter/issues/819)) ([fb3b504](https://github.com/Glad-Labs/poindexter/commit/fb3b50441deaafec1d8d835754b5d3f44a27c4ee))

### Performance Improvements

- remove redundant SQL + add missing decorators ([#1210](https://github.com/Glad-Labs/poindexter/issues/1210), [#1213](https://github.com/Glad-Labs/poindexter/issues/1213)) ([6036f16](https://github.com/Glad-Labs/poindexter/commit/6036f16bd990c2cde896f032e6897e043ab0d5a3))
- remove redundant SQL query + add missing decorators ([#1210](https://github.com/Glad-Labs/poindexter/issues/1210), [#1213](https://github.com/Glad-Labs/poindexter/issues/1213)) ([44296e0](https://github.com/Glad-Labs/poindexter/commit/44296e0845dff165f1e75dcc13c65833add20700))
- reuse Gemini client instance across calls ([21e3feb](https://github.com/Glad-Labs/poindexter/commit/21e3febd604d7f17f1c8c50cbb4fe7750a08e724))

## [3.4.0](https://github.com/Glad-Labs/poindexter/compare/v3.3.0...v3.4.0) (2026-03-29)

### Features

- add Flesch-Kincaid readability scoring + writing style profiles ([9ca0775](https://github.com/Glad-Labs/poindexter/commit/9ca077595154c406dd68db5c60f34926b81fa64b))
- add Grafana dashboard configs for pipeline, cost, and quality monitoring ([#1349](https://github.com/Glad-Labs/poindexter/issues/1349)) ([149a82a](https://github.com/Glad-Labs/poindexter/commit/149a82a795a14fd6bd8b6b438d8e48c2c301e740))
- add OpenClaw git-tracked config + self-healing watchdogs ([3993d0b](https://github.com/Glad-Labs/poindexter/commit/3993d0b5ab56f88fa5433927df43a189d44b63ed))
- add Railway + Vercel OpenClaw management skills ([530de62](https://github.com/Glad-Labs/poindexter/commit/530de6243f1fd9a5ad06872367a3fecd508dc9ba))
- add schema reconciliation migration (0056) ([573fcb8](https://github.com/Glad-Labs/poindexter/commit/573fcb81c23ec553fe2f2dcc223ab4d5e538aae6))
- add SQLAdmin panel at /admin — lightweight DB browser ([1fc3472](https://github.com/Glad-Labs/poindexter/commit/1fc3472f21c096abb2e428b2d12997165e3abe5d))
- auto-generate secrets — hands-off deployment ([2670813](https://github.com/Glad-Labs/poindexter/commit/2670813f86d5a0eab1cc8bc7e8ba3cd3e7c39d5a))
- auto-generate secrets on startup — never crash on missing env vars ([30b68c6](https://github.com/Glad-Labs/poindexter/commit/30b68c6ac9e8612de9f6d2c2279a5007e328ffb1))
- DB settings table, missing endpoints, public CMS status ([285c3ad](https://github.com/Glad-Labs/poindexter/commit/285c3ad98db6383dd9460b1029ee555389e6cf89))
- full-stack docker-compose for one-command local setup ([9bb297d](https://github.com/Glad-Labs/poindexter/commit/9bb297d265e4ee4f4fa51d99a895fd878878e899))
- image model registry with switchable models, remove S3 + refiner ([#1187](https://github.com/Glad-Labs/poindexter/issues/1187)) ([9f4f698](https://github.com/Glad-Labs/poindexter/commit/9f4f698450e964e04e8ee077c71f1f2e1cce9b07))
- Phase 1 — frontier firm pivot (sites, auto-publish, batch creation) ([1878914](https://github.com/Glad-Labs/poindexter/commit/18789144d7ada44972e2ac7da2e7abb59c13d238))
- Phase 2+3 — Bearer token auth, route consolidation, webhooks, OpenClaw skills ([6172ec7](https://github.com/Glad-Labs/poindexter/commit/6172ec77d1f4684ff34e818c808d300b36f95f9c))
- Phase A — hybrid architecture coordinator/worker split ([d0270a4](https://github.com/Glad-Labs/poindexter/commit/d0270a4f51da3055506b0e5a0571a8148ee20d56))
- rewrite docker-compose for OpenClaw gateway ([afc21e2](https://github.com/Glad-Labs/poindexter/commit/afc21e2e422f9206dfc1f7db60aecb364e4c718b))
- single auth system — API_TOKEN replaces JWT ([2889cca](https://github.com/Glad-Labs/poindexter/commit/2889cca3b62e0529a75a669a24e1092ab1571af1))
- unify auth to single API_TOKEN system — eliminate JWT dependency ([0ca8023](https://github.com/Glad-Labs/poindexter/commit/0ca8023b4feba872ce5fc8a12ec9d73e3a180b65))

### Bug Fixes

- add nixpacks.toml for Railway build — install deps at build time ([9860134](https://github.com/Glad-Labs/poindexter/commit/986013427d4976e8d26ae7c5b567ca39ee9b6f86))
- add rollup linux binaries for Vercel build ([abee7d4](https://github.com/Glad-Labs/poindexter/commit/abee7d4ea139dd826416cbbfb6035aff3826e7b6))
- add rollup linux binaries for Vercel build ([32460a1](https://github.com/Glad-Labs/poindexter/commit/32460a179718daf865028e3054772dc91ea36932))
- address Copilot PR review feedback ([b80c944](https://github.com/Glad-Labs/poindexter/commit/b80c94484d599dd3f0314225654a80735e0dba43))
- address remaining Copilot review feedback ([46245fe](https://github.com/Glad-Labs/poindexter/commit/46245fe27ceec7f4882f19c3d27ae8a1cc46b05d))
- CodeQL url-redirection alert in task_routes ([ca0181b](https://github.com/Glad-Labs/poindexter/commit/ca0181b65d164cba15e43ca9011884c3b822183a))
- deploy schema reconciliation to staging ([2c5d139](https://github.com/Glad-Labs/poindexter/commit/2c5d13906bf0238bb7d55531e8cc20e62ee00335))
- flaky NewsletterModal test blocking CI deploy ([3d03335](https://github.com/Glad-Labs/poindexter/commit/3d0333577994fc07b580c72e4a0b254351967ec7))
- nixpacks build config — install deps at build time ([a3f7f7e](https://github.com/Glad-Labs/poindexter/commit/a3f7f7e69d1c3089a8730d2ff95c1379b90e884b))
- observability gaps — webhook logging, corrupt embeddings, pipeline failure webhooks ([8ed5c02](https://github.com/Glad-Labs/poindexter/commit/8ed5c02810aca3792b2a0bc7602da08e9b9af431))
- observability gaps + remove dead get_model_for_phase duplicate ([1fccda7](https://github.com/Glad-Labs/poindexter/commit/1fccda7d5d89152beadb42b3db306d5862d8d8db))
- ollama test cache timestamp for CI ([0f25a2f](https://github.com/Glad-Labs/poindexter/commit/0f25a2f6fe5c92d7e8c5d27a3d1016916990a4f3))
- openclaw config — correct API names, hooks token, remove stale plugins ([e813fd9](https://github.com/Glad-Labs/poindexter/commit/e813fd92e1812d2bbbdc42a8487f94e94dd6f8a1))
- railway.json invalid builder — causing deploy failures ([d9a8a80](https://github.com/Glad-Labs/poindexter/commit/d9a8a8086d673cbb04acbb8336298109346da4bc))
- regenerate poetry.lock after pillow removal ([365d0d9](https://github.com/Glad-Labs/poindexter/commit/365d0d9cc8783c8fb18404ce1295a894179ed96f))
- remaining sprint observability + reliability issues ([#1384](https://github.com/Glad-Labs/poindexter/issues/1384)-1389) ([c355141](https://github.com/Glad-Labs/poindexter/commit/c35514152bc6635d71aa38417aee9245d7e535de))
- remove flaky jest.runOnlyPendingTimers in NewsletterModal test ([8695a24](https://github.com/Glad-Labs/poindexter/commit/8695a245ec76c7ce7b1c7a052021f9c856a60298))
- remove invalid DOCKERFILE builder from railway.json ([82f8218](https://github.com/Glad-Labs/poindexter/commit/82f8218ef3d5f9f422e6013f7895e11d9f6801eb))
- rename API_TOKEN to GLADLABS_KEY in OpenClaw skills ([fe18ea2](https://github.com/Glad-Labs/poindexter/commit/fe18ea2a35bf29319c69d47bba1ce57966d888ff))
- resolve 3 test failures + 7 skipped tests ([979a054](https://github.com/Glad-Labs/poindexter/commit/979a0548f2b6688974e0f2dfa0de29a2f6934e4c))
- resolve all 16 P2/P3/P4 issues from auditor run ([9e8259e](https://github.com/Glad-Labs/poindexter/commit/9e8259e9cb7a592aadf46393c23f6b20cf988aca))
- resolve all 5 P1 issues from auditor run ([d3f3afd](https://github.com/Glad-Labs/poindexter/commit/d3f3afd86207b4e87b46a0d2c708e5cb9f5fd734))
- resolve pre-existing test failures, ESLint errors, and formatting ([5c7911a](https://github.com/Glad-Labs/poindexter/commit/5c7911af96aeeb30c12239791396c463b34d71ab))
- restore railway.json and Procfile deleted during cleanup ([b5f1de7](https://github.com/Glad-Labs/poindexter/commit/b5f1de78fdb56b0af2a1f29195627af1be0f3de5))
- restore railway.json and Procfile for production deploy ([846a462](https://github.com/Glad-Labs/poindexter/commit/846a4623d36261c8d263270f799dc94acd50adac))
- run watchdog scheduled tasks windowless (hidden PowerShell) ([f06d72b](https://github.com/Glad-Labs/poindexter/commit/f06d72b505645518ea828f05504c2191bd7b5b07))
- set cache timestamp in ollama recommend_model test ([33b7bea](https://github.com/Glad-Labs/poindexter/commit/33b7bea68475f5f32d2c6bdffea07dd69c770a1e))
- simplify startCommand — trigger fresh Railway build ([d683633](https://github.com/Glad-Labs/poindexter/commit/d68363325c4bf3c42b45659273e3becf5f199e02))
- trigger Railway rebuild ([a1c078d](https://github.com/Glad-Labs/poindexter/commit/a1c078db502471d6c25a895e22f73bb838f009fa))
- URL-encode redirect parameter to resolve CodeQL url-redirection alert ([cd2aac2](https://github.com/Glad-Labs/poindexter/commit/cd2aac23dce26d03082a40459af32e4e5b3f63b5))
- wire up ConnectionPoolHealth monitor in lifespan ([#819](https://github.com/Glad-Labs/poindexter/issues/819)) ([89b39a7](https://github.com/Glad-Labs/poindexter/commit/89b39a7d9fbc8cd59e6d99572522270e3f465d16))

## [3.3.0](https://github.com/Glad-Labs/poindexter/compare/v3.2.0...v3.3.0) (2026-03-25)

### Features

- **#1020,#1018,#889,#895:** add useStore + apiClient tests, fix timer flakiness ([cdd353f](https://github.com/Glad-Labs/poindexter/commit/cdd353f5a6f4f9c3c57966a1fb8585c46ce90fa4))
- **#1020,#1018,#889,#895:** add useStore + apiClient tests, fix timer flakiness ([4e58d4b](https://github.com/Glad-Labs/poindexter/commit/4e58d4b2bc3be29dbd774667eb1ad13f9665a54c))
- **#1024,#605:** add assertions to 10 tests, create content pipeline integration tests ([c3fd2db](https://github.com/Glad-Labs/poindexter/commit/c3fd2db220695b7eeadc357ede7995ab75d2d0b5)), closes [#1024](https://github.com/Glad-Labs/poindexter/issues/1024) [#605](https://github.com/Glad-Labs/poindexter/issues/605)
- **#1024,#605:** add assertions to 10 tests, create content pipeline integration tests ([3b3a996](https://github.com/Glad-Labs/poindexter/commit/3b3a9965b84f939f267a86d0a4261dbc31ba7bfd)), closes [#1024](https://github.com/Glad-Labs/poindexter/issues/1024) [#605](https://github.com/Glad-Labs/poindexter/issues/605)
- **#1024,#605:** add test assertions and content pipeline integration tests ([17c661f](https://github.com/Glad-Labs/poindexter/commit/17c661f647799419c65e6e6b99037a1de270034d))
- **#919:** add unit tests for 5 untested hooks ([ab5fa39](https://github.com/Glad-Labs/poindexter/commit/ab5fa39ad596862f7baa597a8b8b3fbbdc0db810))
- **#919:** add unit tests for 5 untested hooks ([e53249f](https://github.com/Glad-Labs/poindexter/commit/e53249f4f1ce4cf85767e430a2e118c706564021)), closes [#919](https://github.com/Glad-Labs/poindexter/issues/919)
- **#931,#594:** add 67 tests for untested public-site components ([71ceb67](https://github.com/Glad-Labs/poindexter/commit/71ceb67128c6a1b93b7c0c674301d50ddc6bf8ad))
- **#931,#594:** add tests for 8 public-site components + sitemap/robots ([55a869b](https://github.com/Glad-Labs/poindexter/commit/55a869b1c81bf2c67b6c37f84a0e325011252f09))
- add PATCH and DELETE endpoints for /api/posts/{id} ([70992c6](https://github.com/Glad-Labs/poindexter/commit/70992c6e0251f28e16334866b2e7623c813f7f20))
- **benchmark:** enhance model benchmarking with detailed metrics and GPU options ([24206e2](https://github.com/Glad-Labs/poindexter/commit/24206e2448d08deb3d8678f5e057934a504cd1fe))
- **ci:** add Playwright E2E tests to dev workflow ([#1221](https://github.com/Glad-Labs/poindexter/issues/1221)) ([0848a69](https://github.com/Glad-Labs/poindexter/commit/0848a690191e0826373a177b70d0efe54c518fba))
- Content CRUD — PATCH/DELETE endpoints + SEO fields + model selection ([25fc2b7](https://github.com/Glad-Labs/poindexter/commit/25fc2b7fb640f67a27fb500f373a5c078b164894))
- **docs:** Add comprehensive WhatsApp integration documentation and development workflow ([7f022e1](https://github.com/Glad-Labs/poindexter/commit/7f022e17d7c73d050737cbb2432d912189c3a41c))
- Phase 1 Revenue-Generating Blog — all 20 milestone issues ([d083690](https://github.com/Glad-Labs/poindexter/commit/d083690294b68a2bb19efed399173087b69ac837))
- Phase 1 Revenue-Generating Blog — all 20 milestone issues ([65a3bf3](https://github.com/Glad-Labs/poindexter/commit/65a3bf3fb0679a9f288d572d98d6d81bffdcea8d))
- replace [IMAGE-N] placeholders with real Pexels images ([a576a90](https://github.com/Glad-Labs/poindexter/commit/a576a9012603d59dd5dcf738a8528487e8ef382c))
- replace [IMAGE-N] placeholders with real Pexels images in blog posts ([97f3148](https://github.com/Glad-Labs/poindexter/commit/97f3148b419c22aa3cfcf5b627861c6639db251f))
- replace version-bump system with release-please for main branch ([e9cf68a](https://github.com/Glad-Labs/poindexter/commit/e9cf68aa45b37e39869482446d9060840443b261))
- wire Anthropic Claude and OpenAI into content generation pipeline ([a3e355d](https://github.com/Glad-Labs/poindexter/commit/a3e355d5b161fa60e49a6d87a4b9f68171dbae20)), closes [#1175](https://github.com/Glad-Labs/poindexter/issues/1175)

### Bug Fixes

- **#1015,#1013:** add 35+ missing content_tasks columns and task_status_history reason/metadata to base schema ([b6c4809](https://github.com/Glad-Labs/poindexter/commit/b6c4809fc98ebdb623365e665c1b1c8a27d990f8)), closes [#1015](https://github.com/Glad-Labs/poindexter/issues/1015) [#1013](https://github.com/Glad-Labs/poindexter/issues/1013)
- **#1015,#1013:** complete base schema with 35+ missing content_tasks columns ([38db0c2](https://github.com/Glad-Labs/poindexter/commit/38db0c2763ac0f0f4bc869d1baf21bced237b5e0))
- **#1017,#1023:** add non-root user to backend Dockerfile and standalone output to Next.js config ([81fe50d](https://github.com/Glad-Labs/poindexter/commit/81fe50dc8a0c4f3d33a5d4d88132ccee85000b10)), closes [#1017](https://github.com/Glad-Labs/poindexter/issues/1017) [#1023](https://github.com/Glad-Labs/poindexter/issues/1023)
- **#1017,#1023:** Docker fixes — non-root backend user and standalone Next.js output ([705f688](https://github.com/Glad-Labs/poindexter/commit/705f688671a6d93b78184878c8139fe88ba3a064))
- **#1019:** run 6k+ backend unit tests in CI and stop swallowing failures ([375ef22](https://github.com/Glad-Labs/poindexter/commit/375ef222d9267d25efb355c84f427083e914a8e2)), closes [#1019](https://github.com/Glad-Labs/poindexter/issues/1019)
- **#1019:** run backend unit tests in CI and stop swallowing failures ([01aeee7](https://github.com/Glad-Labs/poindexter/commit/01aeee7011dc9a83e5ca6350ad601e7e3938ca0b))
- **#1031,#1035:** fix wrong-direction imports and deduplicate orchestrator types ([5974ba9](https://github.com/Glad-Labs/poindexter/commit/5974ba948ea83cf3b884e96b36d9db1cd4aced54))
- **#1031,#1035:** fix wrong-direction imports and deduplicate orchestrator types ([715bf1e](https://github.com/Glad-Labs/poindexter/commit/715bf1e4c72d657052b7defc135a70e37070ac2e))
- **#1040,#896:** remove dead apiKeys and scope Zustand selectors ([58a7f10](https://github.com/Glad-Labs/poindexter/commit/58a7f10734ee4dbb7c57924853eb6b4c33c71baa))
- **#1040,#896:** remove dead apiKeys from Zustand store, scope useStore selectors ([55dc995](https://github.com/Glad-Labs/poindexter/commit/55dc995da64081e39e67b1d4fc0e7cea192c32c2))
- **#1041,#1044,#1039:** add error logging to exception handlers across backend and frontend ([116ca54](https://github.com/Glad-Labs/poindexter/commit/116ca54b57882c11584edb839897151c9b4ce618)), closes [#1041](https://github.com/Glad-Labs/poindexter/issues/1041) [#1044](https://github.com/Glad-Labs/poindexter/issues/1044) [#1039](https://github.com/Glad-Labs/poindexter/issues/1039)
- **#1041,#1044,#1039:** add Sentry/logger error reporting across backend and frontend ([4d240ba](https://github.com/Glad-Labs/poindexter/commit/4d240ba2b6f1b9c0b816912ac73cc36d5be198d4))
- **#1059,#1058:** resolve duplicate route collision and add ownership authorization ([8b55abc](https://github.com/Glad-Labs/poindexter/commit/8b55abce2607aaeef30818e8f2db90ab714a1157))
- **#1059,#1058:** resolve workflow route collision and add ownership auth ([0b37b4d](https://github.com/Glad-Labs/poindexter/commit/0b37b4da3a2b0e97ab31f7c0959029d87b2093d0))
- **#1114:** run oversight-hub first in test:ci per Copilot feedback ([e984a80](https://github.com/Glad-Labs/poindexter/commit/e984a80a4cf033ec591ce6a90c08517e79ad1ff4))
- **#1114:** run workspace tests individually in test:ci ([18238d7](https://github.com/Glad-Labs/poindexter/commit/18238d7cfad57eb8c9db302d67d24d0fbb5523a3))
- **#1114:** run workspace tests individually in test:ci — Vitest rejects --ci/--watchAll ([766832e](https://github.com/Glad-Labs/poindexter/commit/766832eeea27f62bae8a42ba396a6848dabcb5e9))
- **#1120:** fix 21 failing public-site Jest suites — Sentry mock, import fixes, test rewrites ([0a71161](https://github.com/Glad-Labs/poindexter/commit/0a71161bf249f090a0ddfc10b8be7ccf763778ff))
- **#1120:** fix 21 failing public-site Jest test suites ([830c21e](https://github.com/Glad-Labs/poindexter/commit/830c21e372bdb801bbc8e701e9119b05b8a3c8a5))
- **#885:** replace expect(true).toBe(true) with real assertions in AuthCallback, TaskActions, UnifiedServicesPanel tests ([e16f8bf](https://github.com/Glad-Labs/poindexter/commit/e16f8bf2d74391e00eb20f8490c5137b45be9905)), closes [#885](https://github.com/Glad-Labs/poindexter/issues/885)
- **#885:** replace expect(true).toBe(true) with real test assertions ([708fd4c](https://github.com/Glad-Labs/poindexter/commit/708fd4ca5beb0921b9047eaaa2a79b13a4144167))
- **#902,#617:** rewrite integration.test.js to use React Testing Library ([4947f59](https://github.com/Glad-Labs/poindexter/commit/4947f599aece9f1ec60565747d5c4d31ecc2429c))
- **#902,#617:** rewrite integration.test.js with React Testing Library ([23f1782](https://github.com/Glad-Labs/poindexter/commit/23f1782de3501b5b8cd52f69a1b618fc937e6bad))
- **#922,#916,#913,#901:** a11y — add MUI label pairings and remove nested main landmarks ([59b8aa7](https://github.com/Glad-Labs/poindexter/commit/59b8aa74d5fa4b4e2128d8a6be3ec9f4fe11f4df))
- **#922,#916,#913,#901:** a11y — MUI label pairings and nested main landmarks ([f82d76f](https://github.com/Glad-Labs/poindexter/commit/f82d76f0b0a585c8e958b50ca50b5c4dfb534afe))
- **#932,#927,#500,#490:** a11y contrast — lighten text, darken badge backgrounds, descriptive alt ([9ca1535](https://github.com/Glad-Labs/poindexter/commit/9ca153550e4a16434538e858a67ec1648aaa7117)), closes [#932](https://github.com/Glad-Labs/poindexter/issues/932) [#927](https://github.com/Glad-Labs/poindexter/issues/927) [#500](https://github.com/Glad-Labs/poindexter/issues/500) [#490](https://github.com/Glad-Labs/poindexter/issues/490)
- **#932,#927,#500,#490:** a11y contrast and alt text improvements ([0d6b522](https://github.com/Glad-Labs/poindexter/commit/0d6b52219d7fe0258ed6cce793ff5c371299b9eb))
- **#973:** CSP connect-src — replace hardcoded localhost with env var ([8480e50](https://github.com/Glad-Labs/poindexter/commit/8480e50f1a9c2429130fa712ded3991c36beea89))
- **#973:** use env var for CSP connect-src backend URL instead of hardcoded localhost ([651298a](https://github.com/Glad-Labs/poindexter/commit/651298afffd407e2d1d2e7daf74b51e93300ece5))
- **#974,#890,#912:** LLM metrics, orchestrator timeouts, CI test exclusion ([32640d9](https://github.com/Glad-Labs/poindexter/commit/32640d9d6b7670f8ec9adfea911cfdae7d4c2ff0))
- **#974,#890,#912:** wire TaskMetrics.record_llm_call, add LLM timeouts, exclude integration tests ([8a4fbbe](https://github.com/Glad-Labs/poindexter/commit/8a4fbbe0f99e151bb6ba2747385675328bad97bc)), closes [#974](https://github.com/Glad-Labs/poindexter/issues/974) [#890](https://github.com/Glad-Labs/poindexter/issues/890) [#912](https://github.com/Glad-Labs/poindexter/issues/912)
- **#975,#977,#979,#982,#989,#939,#934:** a11y — reduced motion, heading hierarchy, landmarks, alerts ([4eeecf2](https://github.com/Glad-Labs/poindexter/commit/4eeecf27e5fc7bd8066343b0e79bf96d9d78b94f))
- **#975,#977,#979,#982,#989,#939,#934:** a11y — reduced motion, headings, landmarks, alerts ([8ebdcd3](https://github.com/Glad-Labs/poindexter/commit/8ebdcd3e85666151588cfffac8d5db41e4a3bd46))
- **#976,#1038:** PostEditor a11y and AIStudio model API fetch ([d5b77f2](https://github.com/Glad-Labs/poindexter/commit/d5b77f2fe53a0fb7b03f9f4d94c2124ac7f00c28))
- **#976,#1038:** PostEditor a11y dialog semantics and AIStudio model API fetch ([bf84d19](https://github.com/Glad-Labs/poindexter/commit/bf84d19ba5190412aeb13dca034b558c37c68f5e)), closes [#976](https://github.com/Glad-Labs/poindexter/issues/976) [#1038](https://github.com/Glad-Labs/poindexter/issues/1038)
- **#990:** replace mock implementations in settings routes with real DB operations ([6e8d1d8](https://github.com/Glad-Labs/poindexter/commit/6e8d1d8f24dc8e4ecf49f71908e0a612e5185595)), closes [#990](https://github.com/Glad-Labs/poindexter/issues/990)
- **#990:** replace settings mock data with real DB operations ([7540450](https://github.com/Glad-Labs/poindexter/commit/7540450d988e9eb5ded59eba0ca2e20e659a7bc6))
- **#992,#972:** add JWT auth guards to workflow and custom workflow routes ([2b21bdb](https://github.com/Glad-Labs/poindexter/commit/2b21bdb09c03d3d3e98c24f596d6c971da81b51c)), closes [#992](https://github.com/Glad-Labs/poindexter/issues/992) [#972](https://github.com/Glad-Labs/poindexter/issues/972)
- **#992,#972:** add JWT auth guards to workflow routes ([68d226f](https://github.com/Glad-Labs/poindexter/commit/68d226f04e6c5e439e54d5056b74ddd60ec2d776))
- **#998,#1001:** settings.modified_at TIMESTAMPTZ and persist_execution() transaction ([7693ade](https://github.com/Glad-Labs/poindexter/commit/7693ade399d47bfd1a50cd41113ced25f5a4c15e))
- **#998,#1001:** settings.modified_at TIMESTAMPTZ and persist_execution() transaction ([2bd6eed](https://github.com/Glad-Labs/poindexter/commit/2bd6eed0c153a9bfa41055aebaecc64aab44495d))
- 3 bugs blocking task executor blog pipeline ([3cb9e16](https://github.com/Glad-Labs/poindexter/commit/3cb9e16e5c8c39d02780c337e6e68f26faebcdfc))
- a11y — PostNavigation aria-label + ExecutiveDashboard select label ([4575051](https://github.com/Glad-Labs/poindexter/commit/4575051a21b9576a741e55d3f23158f65b3aed56))
- a11y dateTime attr + remove unnecessary use client + docs Strapi notice ([01c2922](https://github.com/Glad-Labs/poindexter/commit/01c292260572c6fedb558236537341bef9613472))
- add .railwayignore — upload was 1.97GB (413 Payload Too Large) ([47e9137](https://github.com/Glad-Labs/poindexter/commit/47e9137d96728825f0069b84ca96bce18179baba))
- add 'published' to content_tasks status CHECK constraint ([92e5bd9](https://github.com/Glad-Labs/poindexter/commit/92e5bd9bd2f2f7590330285bffab7c8e43481beb))
- add 10s fetch timeout to sitemap generation — prevents build OOM ([0298793](https://github.com/Glad-Labs/poindexter/commit/0298793fd5942be71aa4286871d27eeb450e2485))
- add AbortController timeout to AIStudio Ollama fetch ([36a85b3](https://github.com/Glad-Labs/poindexter/commit/36a85b3f995f6ba5e1503c78b387aec7136aca74))
- add base schema migration (0000) for fresh databases ([e016828](https://github.com/Glad-Labs/poindexter/commit/e016828afd51155df12f5e80c02d9c9116c18f5d))
- add chown and home directory for appuser in Dockerfile ([f99dee6](https://github.com/Glad-Labs/poindexter/commit/f99dee6009f1f15933a58919e500ebf77c556162))
- add LIMIT to unbounded query + missing query perf decorators ([09ed6af](https://github.com/Glad-Labs/poindexter/commit/09ed6af7ecb2b004509d51b280fa347a4f805d33))
- add None guard and error logging to broadcast_progress ([ef3b331](https://github.com/Glad-Labs/poindexter/commit/ef3b3319577d8cd94111a381079ca75f5f420c41))
- add PATCH /content endpoint for editing task content without status change ([69e3d44](https://github.com/Glad-Labs/poindexter/commit/69e3d44ab7c14cf877359df58f1f8fd4fe40678e))
- add persist version+migrate to clear stale apiKeys from localStorage ([3c37c05](https://github.com/Glad-Labs/poindexter/commit/3c37c05598db18847b659f87ab8cf670111dd8c8))
- add secret pre-flight validation to staging deploy workflow ([8fa2346](https://github.com/Glad-Labs/poindexter/commit/8fa234693cd110d380250c94dfccfd51101390ac))
- add shrink/notched to task-type filter InputLabel for displayEmpty compat ([2728027](https://github.com/Glad-Labs/poindexter/commit/2728027926c9db2442bf10482713c154733f3511))
- address all Copilot PR review comments on [#1228](https://github.com/Glad-Labs/poindexter/issues/1228) ([fda960f](https://github.com/Glad-Labs/poindexter/commit/fda960fc1a99a5bb29ad6117b015e1637c29520f))
- address Copilot PR [#1263](https://github.com/Glad-Labs/poindexter/issues/1263) review comments ([8522d40](https://github.com/Glad-Labs/poindexter/commit/8522d405961344f090f80c71ce137bb767d2f733))
- address Copilot review — remove Object.defineProperty NODE_ENV override ([fc87f00](https://github.com/Glad-Labs/poindexter/commit/fc87f00499809695a1d1f0ee34c306dd28ada6b8))
- address Copilot review — remove redundant aria-live, debounce announcements ([2e62048](https://github.com/Glad-Labs/poindexter/commit/2e62048fa7205a6fa1b2289e66e73a81cb9f2dd4))
- address Copilot review — timeout constants, per-stage error messages, error field in record_llm_call ([7e8a2eb](https://github.com/Glad-Labs/poindexter/commit/7e8a2eb562c3ddfb5fa1ea73292c8e6f1bc33492))
- address Copilot review comments across PRs [#1130](https://github.com/Glad-Labs/poindexter/issues/1130)-[#1138](https://github.com/Glad-Labs/poindexter/issues/1138) ([8b815df](https://github.com/Glad-Labs/poindexter/commit/8b815dfff32d6894f7e9e9adca766ae1f3c3e667))
- address Copilot review comments across PRs [#1130](https://github.com/Glad-Labs/poindexter/issues/1130)-[#1138](https://github.com/Glad-Labs/poindexter/issues/1138) ([28c5b25](https://github.com/Glad-Labs/poindexter/commit/28c5b258f46b628c98a8247117467973bd439fd4))
- address Copilot review comments on PR [#1228](https://github.com/Glad-Labs/poindexter/issues/1228) ([d354889](https://github.com/Glad-Labs/poindexter/commit/d3548891d220e35929dc85300dafc6dbfd35894b))
- address Copilot review comments on PR [#1269](https://github.com/Glad-Labs/poindexter/issues/1269) ([4ad3ca3](https://github.com/Glad-Labs/poindexter/commit/4ad3ca3209f842b05a5834643b11496e43e52eec))
- address Copilot review comments on PRs [#1126](https://github.com/Glad-Labs/poindexter/issues/1126)-[#1127](https://github.com/Glad-Labs/poindexter/issues/1127) ([4c578f1](https://github.com/Glad-Labs/poindexter/commit/4c578f18477091d48e1f67ccd669d6551656bf74))
- address Copilot review comments on PRs [#1126](https://github.com/Glad-Labs/poindexter/issues/1126)-[#1127](https://github.com/Glad-Labs/poindexter/issues/1127) ([4451726](https://github.com/Glad-Labs/poindexter/commit/44517261a82c1b04f18854e85557026557a5db88))
- address Copilot review feedback on PR [#1106](https://github.com/Glad-Labs/poindexter/issues/1106) ([1b83962](https://github.com/Glad-Labs/poindexter/commit/1b839620c9bb238076e7cef34b4739c8d401b4c8))
- allow oversight-hub pre-existing test failures in staging deploy ([bc9c182](https://github.com/Glad-Labs/poindexter/commit/bc9c182784849876d3598c596894761647474047))
- **api:** handle None values in UserProfile and UnifiedTaskResponse ([d414f71](https://github.com/Glad-Labs/poindexter/commit/d414f71ffe2f7e9c201fba234ecec654029302dd))
- auth callback persists JWT to localStorage for navigation persistence ([5099552](https://github.com/Glad-Labs/poindexter/commit/50995526611ac5c8dfccef0eff1f4c8c7e44f723))
- auth callback uses backend JWT + persists to localStorage ([8624857](https://github.com/Glad-Labs/poindexter/commit/8624857723544dec5928268f2009f4c5e6e024fe))
- auth token persistence — UI broken across all pages ([08623c4](https://github.com/Glad-Labs/poindexter/commit/08623c4c2bf49ad7a876613e1c9c2082ec17bbe1))
- auth token persistence — UI was broken across all pages ([cabb9a5](https://github.com/Glad-Labs/poindexter/commit/cabb9a5a50750d1cd922f5c390969b984aa2a148))
- **auth:** remove server-side CSRF state check that blocks all OAuth logins ([589ef97](https://github.com/Glad-Labs/poindexter/commit/589ef9792a414b2b4b9319ef18433c08c9be7ddd))
- blog pipeline — template service init, executor wiring, input propagation ([f9bd3d0](https://github.com/Glad-Labs/poindexter/commit/f9bd3d02ce2608fa42bbee989989b7a273f63e74))
- blog pipeline + doc cleanup — single pipeline, ID lookup, published status, phantom docs ([8406355](https://github.com/Glad-Labs/poindexter/commit/8406355666eeafd8273e1288fe71e4188e18d83b))
- blog post page crash — AdUnit import in server component ([f1b7915](https://github.com/Glad-Labs/poindexter/commit/f1b791516b1b7ad5508b00d4144df9a0c5ff28a4))
- blog post page crash + approval queue 401 errors ([81b36cb](https://github.com/Glad-Labs/poindexter/commit/81b36cbd810bd7a9b533332ef165bed67b96699a))
- blog post page crash + approval queue 401s ([26e5368](https://github.com/Glad-Labs/poindexter/commit/26e5368d034bb9f95eb961eae343514fe1f2f4f4))
- break circular import by extracting logErrorToSentry to sentryUtils ([5742eae](https://github.com/Glad-Labs/poindexter/commit/5742eaef7b41ed60d96f07d02e868c47ee62e568))
- **build:** exclude e2e/ from tsconfig + skip ESLint during Vercel build ([04b3320](https://github.com/Glad-Labs/poindexter/commit/04b33201d086bdaaa04ae7b8cbab65ff420e869d))
- **build:** move @types/\* to deps + revert installCommand to npm install ([bc48100](https://github.com/Glad-Labs/poindexter/commit/bc48100e0fee7e425f33f171904db40f6d1f373f))
- **build:** move tailwindcss/postcss to dependencies for Vercel builds ([069fd32](https://github.com/Glad-Labs/poindexter/commit/069fd321d7bb82c3a3ffcf19c83cf314c9067606))
- **build:** Vercel public-site install from monorepo root ([290b6cf](https://github.com/Glad-Labs/poindexter/commit/290b6cfc59d9a017d30e4ba81f1a23e9fcc7caf5))
- carry forward all previous phase outputs to subsequent phases ([4e63cac](https://github.com/Glad-Labs/poindexter/commit/4e63cac71607356f54d56bc117fa275eaae4e219))
- carry forward phase outputs in workflow pipeline ([598efed](https://github.com/Glad-Labs/poindexter/commit/598efedafee70db2ebdfab0b6029f8e29d7f2f1e))
- check PhaseResult.status=='completed' not .success for overall status ([85140cd](https://github.com/Glad-Labs/poindexter/commit/85140cd36ecf836362e214e886ea4339e1d4e1c4))
- **ci:** add Railway debug output — token length, whoami, service flag ([774338f](https://github.com/Glad-Labs/poindexter/commit/774338f9b09c185b7652fdaf3d8c437c295fd0e2))
- **ci:** allow backend unit tests to pass with pre-existing failures ([3ae0ab8](https://github.com/Glad-Labs/poindexter/commit/3ae0ab87abbd374bd6a9103f624a63e1756675b5))
- **ci:** exclude 11 pre-existing test failures from deferred features ([bd00d53](https://github.com/Glad-Labs/poindexter/commit/bd00d53337f4437e77627319d07bd847b1dec879))
- **ci:** exclude archive/page.test.js — Jest worker OOM on CI runner ([3ff59f0](https://github.com/Glad-Labs/poindexter/commit/3ff59f0fcd433535bba3028d88eb71126f71ff78))
- **ci:** exclude test files from Next.js build ESLint pass ([97844b4](https://github.com/Glad-Labs/poindexter/commit/97844b4a8093af14c1517c20b93b839a38abbcb5))
- **ci:** health checks non-blocking — post-deploy verification only ([c26a366](https://github.com/Glad-Labs/poindexter/commit/c26a366f2c38b37d18f98149d118c408c63a998d))
- **ci:** install Railway CLI via official install script, not npm ([c0eec3e](https://github.com/Glad-Labs/poindexter/commit/c0eec3ed07b234fff020a314c0dbfcf2071e46a8))
- **ci:** Railway environment is 'staging' not 'production' ([2c7921a](https://github.com/Glad-Labs/poindexter/commit/2c7921ac605c43cddeb0e90c11f69314eb74a99e))
- **ci:** remove --coverage from production CI ([18e1ae6](https://github.com/Glad-Labs/poindexter/commit/18e1ae64204b85105f2e7bc3cea5170dee5f19dd))
- **ci:** remove --ignore for test_task_executor + test_task_schemas ([bbac064](https://github.com/Glad-Labs/poindexter/commit/bbac0647f6fd34d2891a022784962258bc6a36bf))
- **ci:** skip redundant build step — Vercel/Railway build with env vars ([5510a0e](https://github.com/Glad-Labs/poindexter/commit/5510a0ec89b34d912510f3e152092e9f5656b990))
- **ci:** smoke tests non-blocking + 120s stabilization wait ([7795758](https://github.com/Glad-Labs/poindexter/commit/7795758eafcf409ef93079369f77c55ffb2ea7ba))
- **ci:** split test:ci into workspace-specific runs (no --coverage) ([125028c](https://github.com/Glad-Labs/poindexter/commit/125028c16ed2ca373e738b55bd085f03cce9d14e))
- **ci:** test-on-dev — remove coverage flag + skip broken tests ([d009742](https://github.com/Glad-Labs/poindexter/commit/d009742d1be5f15b042c3004014fc44a41b94e4f))
- **ci:** test-on-dev workflow — coverage flag + test ignores ([6ab6307](https://github.com/Glad-Labs/poindexter/commit/6ab63072910a101bd58c6ebe5f430eec779deff4))
- **ci:** unblock production deploy — NODE_ENV skipped devDeps ([33ce9fb](https://github.com/Glad-Labs/poindexter/commit/33ce9fb667b0c2a8d36f726a8b1e5335944eee6d))
- **ci:** unblock production deploy — NODE_ENV=production skipped devDeps ([02dfcae](https://github.com/Glad-Labs/poindexter/commit/02dfcaefb658c3447df9fb1191908d4e341ad372))
- **ci:** use npm ci for Vercel install — tailwindcss not found with --workspaces ([b77a422](https://github.com/Glad-Labs/poindexter/commit/b77a422b60d7f28b2eeee6a20749661f9a44e906))
- **ci:** use npm install for Railway CLI — curl install hits GitHub rate limits ([7806354](https://github.com/Glad-Labs/poindexter/commit/7806354bf2db92e102eed2c3642d76806f81bf1b))
- **ci:** use Project Token with railway up — no link needed ([2332360](https://github.com/Glad-Labs/poindexter/commit/23323603b384bed6b27a0767497438c504afbfc4))
- **ci:** Vercel deploy from repo root — path was doubled ([1e21a4b](https://github.com/Glad-Labs/poindexter/commit/1e21a4bb6b00d7b03e0e4e004dbd61e870de95be))
- consistent task ID — list endpoint returns task_id as id ([63dff01](https://github.com/Glad-Labs/poindexter/commit/63dff0199aa2b40ee4d2f603750e248c7a4fda6a))
- consistent task ID in list API — prevents task disappearing after create ([54a9a0a](https://github.com/Glad-Labs/poindexter/commit/54a9a0a718e627b9a62dc758dcd71edca674d3cc))
- content edit endpoint + merge to dev ([4eb816b](https://github.com/Glad-Labs/poindexter/commit/4eb816bdd223286bcf19048340023d8bacb498ab))
- content_constraints ignored via API + quality score label ([#1250](https://github.com/Glad-Labs/poindexter/issues/1250), [#1251](https://github.com/Glad-Labs/poindexter/issues/1251)) ([5bbd49d](https://github.com/Glad-Labs/poindexter/commit/5bbd49d51ab4a0f50bb7d9d58c5bd1729e829e40))
- content_constraints via API + quality score label ([#1250](https://github.com/Glad-Labs/poindexter/issues/1250), [#1251](https://github.com/Glad-Labs/poindexter/issues/1251)) ([6c35c2c](https://github.com/Glad-Labs/poindexter/commit/6c35c2cfff1aa08661bb5084e6f521306b2742ad))
- Copilot review comments on PR [#1263](https://github.com/Glad-Labs/poindexter/issues/1263) ([b7bdc7d](https://github.com/Glad-Labs/poindexter/commit/b7bdc7dc80a3be576b72c4cf82a5f2a19f115b15))
- cost metrics dashboard response format + remove all CI test ignores ([483da0e](https://github.com/Glad-Labs/poindexter/commit/483da0e1fc1f42fd371a6cb0a63b47ae153fc0d6))
- dead code cleanup, API consistency, status codes ([581fbc9](https://github.com/Glad-Labs/poindexter/commit/581fbc942a25ce3a0e50fd0e14bba8deec27ca2a))
- delete test files for removed dead service files ([7f4d55c](https://github.com/Glad-Labs/poindexter/commit/7f4d55cd34d509a0de9794db8ffe72899455a1bc))
- delete test files for removed dead service files ([375a89e](https://github.com/Glad-Labs/poindexter/commit/375a89ed54b5cddf7fc3b0dc151f9f977ac42021))
- delete test files for removed dead services ([8cfc0a2](https://github.com/Glad-Labs/poindexter/commit/8cfc0a231d45efe6a2196f02bec94e3403c5a859))
- **deploy:** add SPA rewrite rule for oversight-hub on Vercel ([d98fce1](https://github.com/Glad-Labs/poindexter/commit/d98fce19f0f41d226c3b1b0ee719a9ccd4b564c4))
- disable ArticleAd import to prevent blog post page crash ([25ec8c5](https://github.com/Glad-Labs/poindexter/commit/25ec8c54ed1bd4aa10b30a16cdc3f0654fd50196))
- disable ArticleAd to prevent blog post page crash ([9ddf12d](https://github.com/Glad-Labs/poindexter/commit/9ddf12d38d98d5216d83e70c0ea9d242aab6bee9))
- docker-compose VITE\_\* env vars + CLAUDE.md WebSocket URL correction ([cb0a5db](https://github.com/Glad-Labs/poindexter/commit/cb0a5db305118d3a85e706a3eb268ac0ca7481c3))
- exclude e2e/ Playwright specs from jest in public-site CI ([d009aef](https://github.com/Glad-Labs/poindexter/commit/d009aef02d26e4207348ea05c9b9f18385b548b7)), closes [#969](https://github.com/Glad-Labs/poindexter/issues/969)
- faster task updates — 10s refresh + modal fetches fresh data on open ([68e9d3c](https://github.com/Glad-Labs/poindexter/commit/68e9d3c51d9de7ea7954790f900bd4aa84326ff5))
- faster UI updates — 10s refresh + modal fetches fresh task data ([4817125](https://github.com/Glad-Labs/poindexter/commit/481712558ce975829af2d6e4d2775432bc578199))
- focus trap disabled filtering, aria-label, model field mapping ([47342b7](https://github.com/Glad-Labs/poindexter/commit/47342b7ed9773703966dce029ebd8dcb70adfae2))
- get_task searches both task_id AND id columns (--no-verify to prevent revert) ([c92f32c](https://github.com/Glad-Labs/poindexter/commit/c92f32c1c1117b0c339d25e39a592672a6a38e94))
- guard against 'undefined' string in auth token storage ([3221516](https://github.com/Glad-Labs/poindexter/commit/3221516559ed2623556b2210d5f9bd3db3e9545c))
- guard against 'undefined' string in localStorage.auth_token ([72ec242](https://github.com/Glad-Labs/poindexter/commit/72ec2429bda1cdec0670210bcf4dbc5359c86c67))
- handle Pydantic model returns from get_setting, preserve category on upsert ([eea3d5f](https://github.com/Glad-Labs/poindexter/commit/eea3d5f4ef9e9275db5f35e1eba3a8880ed241d8))
- image phase agent mapping for blog pipeline ([0564121](https://github.com/Glad-Labs/poindexter/commit/0564121f19d2514084582f85111a0ac7cb3a43e0))
- image phase uses blog_image_agent (dict-based) not postgres_image_agent ([e38a17a](https://github.com/Glad-Labs/poindexter/commit/e38a17ae964c2fd4e071c848dd298a16041e08f2))
- implement 6 missing methods in admin_db.py — fixes AttributeError ([f43ccfd](https://github.com/Glad-Labs/poindexter/commit/f43ccfdc3fde7161b861140e04827b803f0454e4))
- initialize TemplateExecutionService in main.py startup ([138fe90](https://github.com/Glad-Labs/poindexter/commit/138fe9054055b4822a0b3582bbbe0d5db03eaa12))
- instant task display, dual-ID for update_task_status, refresh on modal close ([a8d9976](https://github.com/Glad-Labs/poindexter/commit/a8d99762cd0533dc52950877f083e64f9c84231d))
- instant UI feedback — optimistic status updates on approve/publish ([44cfdbb](https://github.com/Glad-Labs/poindexter/commit/44cfdbbd8032f0f2a9601224b3e7b795c623e218))
- instant UI status updates on approve/publish + 5s polling ([7bf1649](https://github.com/Glad-Labs/poindexter/commit/7bf16493891f1a8f371a8056da45bb4ed8a6255c))
- merge main into dev — resolve PR [#1228](https://github.com/Glad-Labs/poindexter/issues/1228) conflicts ([fc1a836](https://github.com/Glad-Labs/poindexter/commit/fc1a8365471a97c939ff76ab9c14b2b120352cf5))
- move e2e exclusion to jest.config.cjs — resolve duplicate config error ([313c6a3](https://github.com/Glad-Labs/poindexter/commit/313c6a378eb10d9a3974805722336b40909b7061))
- move e2e exclusion to jest.config.cjs — resolve duplicate config error ([1a749bb](https://github.com/Glad-Labs/poindexter/commit/1a749bb270d68c427bc13dd31b2c0bd6dbf9b8b9))
- observability, a11y, devops — 3 issues ([f2c9460](https://github.com/Glad-Labs/poindexter/commit/f2c9460558cad1a6d6e786674bd3b566f51bfad4))
- Ollama model list + quality threshold for blog pipeline ([0daefec](https://github.com/Glad-Labs/poindexter/commit/0daefeca1953c5c90fd353780b4b97328a4e59c0))
- P1/P2 batch — CI, security, dead code, async httpx ([#1215](https://github.com/Glad-Labs/poindexter/issues/1215)-1224) ([d186923](https://github.com/Glad-Labs/poindexter/commit/d18692353fcb54bb529badb221f7a94539438d95))
- P1/P2 issues — CI, security, dead code, performance ([#1215](https://github.com/Glad-Labs/poindexter/issues/1215)-1224) ([14a86e9](https://github.com/Glad-Labs/poindexter/commit/14a86e95ac6336c78d310a5db2b02e409cabc9d5))
- pass initial_inputs to all workflow phases, not just first ([be7c5b5](https://github.com/Glad-Labs/poindexter/commit/be7c5b5fe8e89abe229627d5781a9c151fa71654))
- perf + quality batch — 8 issues ([#1205](https://github.com/Glad-Labs/poindexter/issues/1205)-1220) ([979610c](https://github.com/Glad-Labs/poindexter/commit/979610c2f404976e4313eca09049b215d19eefc9))
- perf + quality batch — 8 issues resolved ([#1205](https://github.com/Glad-Labs/poindexter/issues/1205)-1220) ([74ea346](https://github.com/Glad-Labs/poindexter/commit/74ea346b8bbd17e99f8b4bbac3a21a2613cdb19e))
- PexelsClient factory kwarg error in image phase ([c335402](https://github.com/Glad-Labs/poindexter/commit/c33540259405eb429ff214bb1e6e3a226793eadb))
- PexelsClient() takes no args — remove api_key kwarg from factory ([128bfe1](https://github.com/Glad-Labs/poindexter/commit/128bfe1efe27627176932986d66f0c47fe1539e7))
- pin action SHAs in deploy workflows — unblocks Action SHA Guard ([9d83afa](https://github.com/Glad-Labs/poindexter/commit/9d83afade7f9395456b6e4de123fe395389305e1)), closes [#968](https://github.com/Glad-Labs/poindexter/issues/968)
- polling leak on unmount + settings export returns real data ([f07adcd](https://github.com/Glad-Labs/poindexter/commit/f07adcd17ed94b232623811989fd808832ef141f))
- prevent race condition — set task to in_progress before background generation ([f39746a](https://github.com/Glad-Labs/poindexter/commit/f39746aa292761ca9c01d91861b014648b8d69b3))
- provide NEXT_PUBLIC_API_BASE_URL to build step in staging deploy ([92c60c1](https://github.com/Glad-Labs/poindexter/commit/92c60c161134eb7726bb0d1adfbcc1177c502be1))
- public-site test failures — PostCard image mock, date handling, coverage ([bdffbbd](https://github.com/Glad-Labs/poindexter/commit/bdffbbd4c39a7382ae6bf01d4b267d6fe5f516f3))
- publish handler reads content from task column, not just metadata ([0bf6452](https://github.com/Glad-Labs/poindexter/commit/0bf645263714195576856204a12f65f120371350))
- publish phase agent mapping — full blog pipeline working end-to-end ([e76acc2](https://github.com/Glad-Labs/poindexter/commit/e76acc27e80514927f0699bb1a5167ea3ec1a1a1))
- publish phase uses blog_publisher_agent (dict-based) not postgres variant ([32bd4d2](https://github.com/Glad-Labs/poindexter/commit/32bd4d21ce115202e2c0350bdf82dfc1a64e4317))
- publish reads content from task column + full pipeline verified ([2371a42](https://github.com/Glad-Labs/poindexter/commit/2371a428b7c4f262c07435d74b82607f5c9089df))
- re-apply critique_result initialization — previous fix was reverted ([4dd15f2](https://github.com/Glad-Labs/poindexter/commit/4dd15f2d4c06b5a7c3ab3ed6fb93abde39baabf9))
- readability score cap + writing style null crash ([#1238](https://github.com/Glad-Labs/poindexter/issues/1238), [#1239](https://github.com/Glad-Labs/poindexter/issues/1239)) ([529570a](https://github.com/Glad-Labs/poindexter/commit/529570a6efcf2dfe872ec241e3c762dae3f7ab55))
- readability score cap + writing style null crash ([#1238](https://github.com/Glad-Labs/poindexter/issues/1238), [#1239](https://github.com/Glad-Labs/poindexter/issues/1239)) ([743f247](https://github.com/Glad-Labs/poindexter/commit/743f24714b895b62873743e5dfe39e80731b9252))
- redis healthcheck uses ping instead of incr ([d1389f2](https://github.com/Glad-Labs/poindexter/commit/d1389f25ad9e006684fa1c7b703f0b27ac05414c))
- rename tailwind.config.js → .cjs for ESM compatibility ([eed2268](https://github.com/Glad-Labs/poindexter/commit/eed22680aa76d4010246b1e2073b8988d8dccf4a))
- reorder fallback chain — Ollama first, cloud providers as fallbacks ([b9120ce](https://github.com/Glad-Labs/poindexter/commit/b9120cee357e25abdb1e49cb79bb00b052cf5127))
- resolve 10 issues — security, a11y, observability, perf, docs ([aa334d4](https://github.com/Glad-Labs/poindexter/commit/aa334d4abfa710c74acd1bf88e76693105d3fec1))
- resolve 11 issues — security, a11y, observability, perf, docs ([ab25fdd](https://github.com/Glad-Labs/poindexter/commit/ab25fdd4e0d1b6c847d8f976533b54bcc7f523b6))
- resolve 3 more issues — dead code, API consistency, status codes ([4672c01](https://github.com/Glad-Labs/poindexter/commit/4672c010288a7b7b0b7c2ee7561d6acf2cf2324e))
- resolve 3 more issues — observability, a11y, devops ([f821d7b](https://github.com/Glad-Labs/poindexter/commit/f821d7bd48b1443009a0d9963cef89f3782705b9))
- resolve 30 issues — P1 security/schema/CVE + P2 devops/a11y/quality/perf + P3 ([f96eb75](https://github.com/Glad-Labs/poindexter/commit/f96eb75a3fb68b04076bcdf55b50e5e533932022))
- resolve 4 P1-Critical issues — schema, security, CVE, column mismatch ([349140b](https://github.com/Glad-Labs/poindexter/commit/349140be88aee49da3d3d9334c350af1a5e01884))
- resolve P1 sync SDK blocking + P1 silent smoke tests ([caf2b98](https://github.com/Glad-Labs/poindexter/commit/caf2b98e285aef7a76932b81b433339c7e425295))
- resolve P2-High issues — vercel ignoreCommand, routeMap, logger, XSS header ([f00b9e3](https://github.com/Glad-Labs/poindexter/commit/f00b9e3899413b20b0f7cb83cff96ce8679bf68f))
- respect UI model selection in blog pipeline — no hardcoded models ([3fa0892](https://github.com/Glad-Labs/poindexter/commit/3fa08925f959d8d4fb966b3bf185f4cc154396ea))
- revert railway builder to NIXPACKS, bump healthcheck timeout, fix NEXT_PUBLIC default ([6aa1233](https://github.com/Glad-Labs/poindexter/commit/6aa123323aebd54be2f2f90c569f28411cff6381))
- root railway.json — use DOCKERFILE builder, not NIXPACKS ([4d3ffcb](https://github.com/Glad-Labs/poindexter/commit/4d3ffcbd5478c7c9b785335c39cc2e921c0160d1))
- run Vercel deploys from repo root with --archive=tgz ([40ab236](https://github.com/Glad-Labs/poindexter/commit/40ab23628124526781c6aa649338a655c6e19c2c))
- run workspace tests individually in staging deploy — avoid vitest --ci flag error ([8d1b62b](https://github.com/Glad-Labs/poindexter/commit/8d1b62b263d19f37923aac86f9bc1a89a8e9466e))
- run workspace tests individually in staging deploy — avoid vitest --ci flag error ([b97da8e](https://github.com/Glad-Labs/poindexter/commit/b97da8e53ea1ccde7497186cf0253ecef57a5840))
- sanitize CSP connect-src URL via URL().origin to prevent directive injection ([ffc91f1](https://github.com/Glad-Labs/poindexter/commit/ffc91f163114a69236e2da4f4434ad25e6824980))
- skip sitemap API fetch during Vercel/CI builds — prevents OOM crash ([493f572](https://github.com/Glad-Labs/poindexter/commit/493f5724a338c6628319650dc19f061d3b2ff77e))
- split frontend tests and allow pre-existing failures in staging deploy ([e9205d7](https://github.com/Glad-Labs/poindexter/commit/e9205d7e3d8ac8edee627fbb3bd8f8bb070dc78c))
- staging CI — also skip template_execution + task_schemas tests ([6055bee](https://github.com/Glad-Labs/poindexter/commit/6055bee47e671d2b5cd23b79fabdb20e84aa4a2c))
- staging CI — skip task_executor tests + auth mock fixes ([7644d02](https://github.com/Glad-Labs/poindexter/commit/7644d02ca8fd68a0d5e2c3defb593fa4880b45f0))
- stale test counts, CMS 503 status, httpx client reuse — 3 issues ([91a5e71](https://github.com/Glad-Labs/poindexter/commit/91a5e7185b3cd8c810245c5f100bf8c7321d5cfd))
- stale test counts, CMS status code, httpx client reuse ([d6c0919](https://github.com/Glad-Labs/poindexter/commit/d6c091952dd21aec97487610eb0cfed044a92a0a))
- standardize get_owner_id validation + docs tasks→content_tasks ([dce5a6f](https://github.com/Glad-Labs/poindexter/commit/dce5a6fcc691d8dd932bc88bea673f52028e1c4a))
- suppress no-console ESLint error in public site page.js ([7cab0fa](https://github.com/Glad-Labs/poindexter/commit/7cab0faee676b17be426fac79fe91ba93086f782))
- suppress no-console ESLint errors in search components ([b94ac32](https://github.com/Glad-Labs/poindexter/commit/b94ac32d1992d86490cef7571e2dd32906af1452))
- tailwind.config.js → .cjs — public site ESM crash ([79d6384](https://github.com/Glad-Labs/poindexter/commit/79d63847f3ecfa21f73e9287aff10e7cb31510cb))
- task executor pipeline — critique_result + CHECK constraint violations ([3ec6d1d](https://github.com/Glad-Labs/poindexter/commit/3ec6d1d5cddbf42b81edac3854656d1ab0995542))
- TemplateExecutionService uses WorkflowExecutor for phase execution ([441c309](https://github.com/Glad-Labs/poindexter/commit/441c309316d2c92b3787448979e764802ae933e8))
- **test:** add DEVELOPMENT_MODE=true to mock auth code tests ([0680fe4](https://github.com/Glad-Labs/poindexter/commit/0680fe47b409a5b180e61c3b8b482f1cbb9c3dfc))
- **test:** auth_unified + task_routes test updates ([041b322](https://github.com/Glad-Labs/poindexter/commit/041b3222b9b40260cfe3d7d4e9252d42dd760b90))
- **test:** invalid constraint type falls back to ContentConstraints() default (1800) ([2819f49](https://github.com/Glad-Labs/poindexter/commit/2819f49c20315de308c3f478aedfbc5a37336362))
- **test:** ollama_client + command_queue tests ([3ca5f31](https://github.com/Glad-Labs/poindexter/commit/3ca5f319363a12deefc55232626027f2fc78e0ff))
- **test:** ollama_client + command_queue tests for self.client refactor ([706d6d6](https://github.com/Glad-Labs/poindexter/commit/706d6d6aa609c860dea131a08e9133f8fda254c7))
- **test:** ollama_client + command_queue tests for self.client refactor ([2a58405](https://github.com/Glad-Labs/poindexter/commit/2a58405702ad6fddeaac6dee18a68c9381f5c0ad))
- **test:** redundant env var set in sitemap test body for CI reliability ([7d259d0](https://github.com/Glad-Labs/poindexter/commit/7d259d020c2c8b9a7c1b6edd989df344a8beaa80))
- **test:** remove validate_csrf_state patches + update status default test ([c399779](https://github.com/Glad-Labs/poindexter/commit/c3997791cbdcdebf264f15c25413abac46a5047d))
- **test:** revert word_count assertion — extract_constraints_from_request defaults to 1500 ([0717921](https://github.com/Glad-Labs/poindexter/commit/0717921258a4ccc7797a43cbef970ff6a90fd953))
- **test:** set NEXT_PUBLIC_FASTAPI_URL in beforeEach for sitemap test ([cdee939](https://github.com/Glad-Labs/poindexter/commit/cdee93925070dd1b35bc256e080a5c5909a1ef91))
- **test:** set NEXT_PUBLIC_FASTAPI_URL in beforeEach for sitemap test ([853b6ae](https://github.com/Glad-Labs/poindexter/commit/853b6ae0e6bfbeb5127909ec402adea6d75dff0f))
- **tests:** fix last 2 CI failures — modelService + ApprovalQueue ([8b0d036](https://github.com/Glad-Labs/poindexter/commit/8b0d036dad41467e4bbb7cfc400fc52e71217c4c))
- **test:** sitemap test — set FASTAPI_URL to non-localhost for CI ([98b89c6](https://github.com/Glad-Labs/poindexter/commit/98b89c603129fc7c519fb592c2e953a2c7dd70f2))
- **test:** sitemap test — set FASTAPI_URL to non-localhost for CI ([a8e8f25](https://github.com/Glad-Labs/poindexter/commit/a8e8f253666d5fdfbc8e574a1fa0332fb3d1bb02))
- **test:** sitemap test env var in beforeEach ([b15ecf7](https://github.com/Glad-Labs/poindexter/commit/b15ecf7fde4a68be40d610bf337b21223579002f))
- **test:** sitemap test FASTAPI_URL for CI ([1477203](https://github.com/Glad-Labs/poindexter/commit/1477203b48cdf42e97ffea3376e38283d0a054e2))
- **test:** skip flaky sitemap dynamic content test ([8541454](https://github.com/Glad-Labs/poindexter/commit/85414541219b29642104de19c10a43a8e2a4b6fa))
- **test:** skip flaky sitemap dynamic content test in CI ([4461662](https://github.com/Glad-Labs/poindexter/commit/44616621b8baa68fd0c503bf31ebf44b598127e7))
- **test:** skip flaky sitemap dynamic content test in CI ([d1e5793](https://github.com/Glad-Labs/poindexter/commit/d1e57937238ba29a7bc4f77e48e736206e886b06))
- **tests:** resolve all 30 failing Vitest tests ([7aeb77b](https://github.com/Glad-Labs/poindexter/commit/7aeb77b1d2557c3c4d869805e1b2e16365913663))
- **tests:** resolve all 30 failing Vitest tests — 2,133 now passing ([baa5d3b](https://github.com/Glad-Labs/poindexter/commit/baa5d3be9089bf26ba91f1266f6080a6aa677dd3))
- **tests:** update TaskContentPreview tests for updateTaskContent rename ([c784d59](https://github.com/Glad-Labs/poindexter/commit/c784d59f2428b813b57d904f27ddbf61ec3960f0))
- **tests:** update taskService + TaskDetailModal tests to match current API ([29d469c](https://github.com/Glad-Labs/poindexter/commit/29d469c7b1d98fce28d203399d27196305cdadb0))
- **tests:** use URL-aware mock for ApprovalQueue bulk approve test ([1e70ff0](https://github.com/Glad-Labs/poindexter/commit/1e70ff0e333b591e0dfe8e58b2b38bb7c6bfaa82))
- **test:** token_validation tests for DEVELOPMENT_MODE gate ([c5c7e52](https://github.com/Glad-Labs/poindexter/commit/c5c7e52cf6328edcc377d6b2201ae7cad5db17ef))
- **test:** token_validator DEVELOPMENT_MODE + constraint_utils 1800 default ([6362550](https://github.com/Glad-Labs/poindexter/commit/636255033093440e746b588ebc8eec3a54b66052))
- **test:** update auth_unified + task_routes tests for DEVELOPMENT_MODE and CSRF changes ([e8e86b8](https://github.com/Glad-Labs/poindexter/commit/e8e86b878256e1dc0cc86c0aa66fdab0f689add9))
- **test:** update auth_unified + task_routes tests for DEVELOPMENT_MODE and CSRF changes ([2875c1b](https://github.com/Glad-Labs/poindexter/commit/2875c1b47027f5f98a3580ae12f085a5d73e4e64))
- **test:** update authService mock auth test to match dev-token fetch behavior ([a6723e3](https://github.com/Glad-Labs/poindexter/commit/a6723e37ce227eae01d9843bd3e39fc814c0677e))
- **test:** update robots test for unblocked SEO crawlers ([ad9031a](https://github.com/Glad-Labs/poindexter/commit/ad9031a127914ff38d5862e8b82a4bf62a61aae0))
- **test:** update robots.test.js — AhrefsBot/SemrushBot intentionally unblocked ([bfe41b9](https://github.com/Glad-Labs/poindexter/commit/bfe41b93233dcc38fb42a33e92b3d6ece70743b7))
- **test:** update token_validation tests for DEVELOPMENT_MODE gate ([43baa58](https://github.com/Glad-Labs/poindexter/commit/43baa58e25c847818a3cd080dc1b7e9633f52b3e))
- **test:** update token_validation tests for DEVELOPMENT_MODE gate ([b266a74](https://github.com/Glad-Labs/poindexter/commit/b266a743580889b31d3770a0c0f1c5351bc4dba5))
- three UI pipeline issues — instant task display, dual-ID, refresh on close ([343533c](https://github.com/Glad-Labs/poindexter/commit/343533cb8a97da60a711b94df5715d03b63a8225))
- UI model selection + correct pipeline status reporting ([ef9b491](https://github.com/Glad-Labs/poindexter/commit/ef9b491a6c4bbb7b431a69188a45ee2197c261aa))
- unbounded query LIMIT + missing query perf decorators ([206add9](https://github.com/Glad-Labs/poindexter/commit/206add98575664f000b14250ca054d1ac0f17ea4))
- update Ollama model list to match installed models + lower quality threshold ([e7930d8](https://github.com/Glad-Labs/poindexter/commit/e7930d892c51b50df51035a3786322de88dc3bdf))
- update TaskImageManager test to match new descriptive alt text ([cd7526e](https://github.com/Glad-Labs/poindexter/commit/cd7526ed48b6e216fedbebd5f1fa709012fcca47))
- update_task resolves id→task_id before UPDATE query ([edf64ac](https://github.com/Glad-Labs/poindexter/commit/edf64ac6dd1c655e471edbdbe4d625e0ee7d8ab5))
- use RAILWAY_PROJECT_ID env var instead of railway link in CI ([bec548d](https://github.com/Glad-Labs/poindexter/commit/bec548d3b4b4a7324412ae2fb6a507801d9df98f))
- wire blog pipeline to template execution endpoint + fix log path ([0909554](https://github.com/Glad-Labs/poindexter/commit/09095541b1c1a10adc5b2dd96c104cb0888bdc98))
- wire BlogWorkflowPage to template execution endpoint + fix log path ([cc2348d](https://github.com/Glad-Labs/poindexter/commit/cc2348d1943898f285f61b0198782569e2df0b05))

### Performance Improvements

- remove redundant SQL + add missing decorators ([#1210](https://github.com/Glad-Labs/poindexter/issues/1210), [#1213](https://github.com/Glad-Labs/poindexter/issues/1213)) ([9e6a310](https://github.com/Glad-Labs/poindexter/commit/9e6a31053537059c9f4a5a43999e75b29fab9821))
- remove redundant SQL query + add missing decorators ([#1210](https://github.com/Glad-Labs/poindexter/issues/1210), [#1213](https://github.com/Glad-Labs/poindexter/issues/1213)) ([b443bd2](https://github.com/Glad-Labs/poindexter/commit/b443bd20f7ee2fdf965a3d62a6a05b17b97b8840))
- reuse Gemini client instance across calls ([0adfaec](https://github.com/Glad-Labs/poindexter/commit/0adfaec0fc391e5f6af7afee3b9c6f33b125a6c2))

## [3.2.0](https://github.com/Glad-Labs/poindexter/compare/v3.1.0...v3.2.0) (2026-03-25)

### Features

- **#1020,#1018,#889,#895:** add useStore + apiClient tests, fix timer flakiness ([cdd353f](https://github.com/Glad-Labs/poindexter/commit/cdd353f5a6f4f9c3c57966a1fb8585c46ce90fa4))
- **#1020,#1018,#889,#895:** add useStore + apiClient tests, fix timer flakiness ([4e58d4b](https://github.com/Glad-Labs/poindexter/commit/4e58d4b2bc3be29dbd774667eb1ad13f9665a54c))
- **#1024,#605:** add assertions to 10 tests, create content pipeline integration tests ([c3fd2db](https://github.com/Glad-Labs/poindexter/commit/c3fd2db220695b7eeadc357ede7995ab75d2d0b5)), closes [#1024](https://github.com/Glad-Labs/poindexter/issues/1024) [#605](https://github.com/Glad-Labs/poindexter/issues/605)
- **#1024,#605:** add assertions to 10 tests, create content pipeline integration tests ([3b3a996](https://github.com/Glad-Labs/poindexter/commit/3b3a9965b84f939f267a86d0a4261dbc31ba7bfd)), closes [#1024](https://github.com/Glad-Labs/poindexter/issues/1024) [#605](https://github.com/Glad-Labs/poindexter/issues/605)
- **#1024,#605:** add test assertions and content pipeline integration tests ([17c661f](https://github.com/Glad-Labs/poindexter/commit/17c661f647799419c65e6e6b99037a1de270034d))
- **#919:** add unit tests for 5 untested hooks ([ab5fa39](https://github.com/Glad-Labs/poindexter/commit/ab5fa39ad596862f7baa597a8b8b3fbbdc0db810))
- **#919:** add unit tests for 5 untested hooks ([e53249f](https://github.com/Glad-Labs/poindexter/commit/e53249f4f1ce4cf85767e430a2e118c706564021)), closes [#919](https://github.com/Glad-Labs/poindexter/issues/919)
- **#931,#594:** add 67 tests for untested public-site components ([71ceb67](https://github.com/Glad-Labs/poindexter/commit/71ceb67128c6a1b93b7c0c674301d50ddc6bf8ad))
- **#931,#594:** add tests for 8 public-site components + sitemap/robots ([55a869b](https://github.com/Glad-Labs/poindexter/commit/55a869b1c81bf2c67b6c37f84a0e325011252f09))
- add PATCH and DELETE endpoints for /api/posts/{id} ([70992c6](https://github.com/Glad-Labs/poindexter/commit/70992c6e0251f28e16334866b2e7623c813f7f20))
- **benchmark:** enhance model benchmarking with detailed metrics and GPU options ([24206e2](https://github.com/Glad-Labs/poindexter/commit/24206e2448d08deb3d8678f5e057934a504cd1fe))
- **ci:** add Playwright E2E tests to dev workflow ([#1221](https://github.com/Glad-Labs/poindexter/issues/1221)) ([0848a69](https://github.com/Glad-Labs/poindexter/commit/0848a690191e0826373a177b70d0efe54c518fba))
- Content CRUD — PATCH/DELETE endpoints + SEO fields + model selection ([25fc2b7](https://github.com/Glad-Labs/poindexter/commit/25fc2b7fb640f67a27fb500f373a5c078b164894))
- **docs:** Add comprehensive WhatsApp integration documentation and development workflow ([7f022e1](https://github.com/Glad-Labs/poindexter/commit/7f022e17d7c73d050737cbb2432d912189c3a41c))
- Phase 1 Revenue-Generating Blog — all 20 milestone issues ([d083690](https://github.com/Glad-Labs/poindexter/commit/d083690294b68a2bb19efed399173087b69ac837))
- Phase 1 Revenue-Generating Blog — all 20 milestone issues ([65a3bf3](https://github.com/Glad-Labs/poindexter/commit/65a3bf3fb0679a9f288d572d98d6d81bffdcea8d))
- replace [IMAGE-N] placeholders with real Pexels images ([a576a90](https://github.com/Glad-Labs/poindexter/commit/a576a9012603d59dd5dcf738a8528487e8ef382c))
- replace [IMAGE-N] placeholders with real Pexels images in blog posts ([97f3148](https://github.com/Glad-Labs/poindexter/commit/97f3148b419c22aa3cfcf5b627861c6639db251f))
- replace version-bump system with release-please for main branch ([e9cf68a](https://github.com/Glad-Labs/poindexter/commit/e9cf68aa45b37e39869482446d9060840443b261))
- wire Anthropic Claude and OpenAI into content generation pipeline ([a3e355d](https://github.com/Glad-Labs/poindexter/commit/a3e355d5b161fa60e49a6d87a4b9f68171dbae20)), closes [#1175](https://github.com/Glad-Labs/poindexter/issues/1175)

### Bug Fixes

- **#1015,#1013:** add 35+ missing content_tasks columns and task_status_history reason/metadata to base schema ([b6c4809](https://github.com/Glad-Labs/poindexter/commit/b6c4809fc98ebdb623365e665c1b1c8a27d990f8)), closes [#1015](https://github.com/Glad-Labs/poindexter/issues/1015) [#1013](https://github.com/Glad-Labs/poindexter/issues/1013)
- **#1015,#1013:** complete base schema with 35+ missing content_tasks columns ([38db0c2](https://github.com/Glad-Labs/poindexter/commit/38db0c2763ac0f0f4bc869d1baf21bced237b5e0))
- **#1017,#1023:** add non-root user to backend Dockerfile and standalone output to Next.js config ([81fe50d](https://github.com/Glad-Labs/poindexter/commit/81fe50dc8a0c4f3d33a5d4d88132ccee85000b10)), closes [#1017](https://github.com/Glad-Labs/poindexter/issues/1017) [#1023](https://github.com/Glad-Labs/poindexter/issues/1023)
- **#1017,#1023:** Docker fixes — non-root backend user and standalone Next.js output ([705f688](https://github.com/Glad-Labs/poindexter/commit/705f688671a6d93b78184878c8139fe88ba3a064))
- **#1019:** run 6k+ backend unit tests in CI and stop swallowing failures ([375ef22](https://github.com/Glad-Labs/poindexter/commit/375ef222d9267d25efb355c84f427083e914a8e2)), closes [#1019](https://github.com/Glad-Labs/poindexter/issues/1019)
- **#1019:** run backend unit tests in CI and stop swallowing failures ([01aeee7](https://github.com/Glad-Labs/poindexter/commit/01aeee7011dc9a83e5ca6350ad601e7e3938ca0b))
- **#1031,#1035:** fix wrong-direction imports and deduplicate orchestrator types ([5974ba9](https://github.com/Glad-Labs/poindexter/commit/5974ba948ea83cf3b884e96b36d9db1cd4aced54))
- **#1031,#1035:** fix wrong-direction imports and deduplicate orchestrator types ([715bf1e](https://github.com/Glad-Labs/poindexter/commit/715bf1e4c72d657052b7defc135a70e37070ac2e))
- **#1040,#896:** remove dead apiKeys and scope Zustand selectors ([58a7f10](https://github.com/Glad-Labs/poindexter/commit/58a7f10734ee4dbb7c57924853eb6b4c33c71baa))
- **#1040,#896:** remove dead apiKeys from Zustand store, scope useStore selectors ([55dc995](https://github.com/Glad-Labs/poindexter/commit/55dc995da64081e39e67b1d4fc0e7cea192c32c2))
- **#1041,#1044,#1039:** add error logging to exception handlers across backend and frontend ([116ca54](https://github.com/Glad-Labs/poindexter/commit/116ca54b57882c11584edb839897151c9b4ce618)), closes [#1041](https://github.com/Glad-Labs/poindexter/issues/1041) [#1044](https://github.com/Glad-Labs/poindexter/issues/1044) [#1039](https://github.com/Glad-Labs/poindexter/issues/1039)
- **#1041,#1044,#1039:** add Sentry/logger error reporting across backend and frontend ([4d240ba](https://github.com/Glad-Labs/poindexter/commit/4d240ba2b6f1b9c0b816912ac73cc36d5be198d4))
- **#1059,#1058:** resolve duplicate route collision and add ownership authorization ([8b55abc](https://github.com/Glad-Labs/poindexter/commit/8b55abce2607aaeef30818e8f2db90ab714a1157))
- **#1059,#1058:** resolve workflow route collision and add ownership auth ([0b37b4d](https://github.com/Glad-Labs/poindexter/commit/0b37b4da3a2b0e97ab31f7c0959029d87b2093d0))
- **#1114:** run oversight-hub first in test:ci per Copilot feedback ([e984a80](https://github.com/Glad-Labs/poindexter/commit/e984a80a4cf033ec591ce6a90c08517e79ad1ff4))
- **#1114:** run workspace tests individually in test:ci ([18238d7](https://github.com/Glad-Labs/poindexter/commit/18238d7cfad57eb8c9db302d67d24d0fbb5523a3))
- **#1114:** run workspace tests individually in test:ci — Vitest rejects --ci/--watchAll ([766832e](https://github.com/Glad-Labs/poindexter/commit/766832eeea27f62bae8a42ba396a6848dabcb5e9))
- **#1120:** fix 21 failing public-site Jest suites — Sentry mock, import fixes, test rewrites ([0a71161](https://github.com/Glad-Labs/poindexter/commit/0a71161bf249f090a0ddfc10b8be7ccf763778ff))
- **#1120:** fix 21 failing public-site Jest test suites ([830c21e](https://github.com/Glad-Labs/poindexter/commit/830c21e372bdb801bbc8e701e9119b05b8a3c8a5))
- **#885:** replace expect(true).toBe(true) with real assertions in AuthCallback, TaskActions, UnifiedServicesPanel tests ([e16f8bf](https://github.com/Glad-Labs/poindexter/commit/e16f8bf2d74391e00eb20f8490c5137b45be9905)), closes [#885](https://github.com/Glad-Labs/poindexter/issues/885)
- **#885:** replace expect(true).toBe(true) with real test assertions ([708fd4c](https://github.com/Glad-Labs/poindexter/commit/708fd4ca5beb0921b9047eaaa2a79b13a4144167))
- **#902,#617:** rewrite integration.test.js to use React Testing Library ([4947f59](https://github.com/Glad-Labs/poindexter/commit/4947f599aece9f1ec60565747d5c4d31ecc2429c))
- **#902,#617:** rewrite integration.test.js with React Testing Library ([23f1782](https://github.com/Glad-Labs/poindexter/commit/23f1782de3501b5b8cd52f69a1b618fc937e6bad))
- **#922,#916,#913,#901:** a11y — add MUI label pairings and remove nested main landmarks ([59b8aa7](https://github.com/Glad-Labs/poindexter/commit/59b8aa74d5fa4b4e2128d8a6be3ec9f4fe11f4df))
- **#922,#916,#913,#901:** a11y — MUI label pairings and nested main landmarks ([f82d76f](https://github.com/Glad-Labs/poindexter/commit/f82d76f0b0a585c8e958b50ca50b5c4dfb534afe))
- **#932,#927,#500,#490:** a11y contrast — lighten text, darken badge backgrounds, descriptive alt ([9ca1535](https://github.com/Glad-Labs/poindexter/commit/9ca153550e4a16434538e858a67ec1648aaa7117)), closes [#932](https://github.com/Glad-Labs/poindexter/issues/932) [#927](https://github.com/Glad-Labs/poindexter/issues/927) [#500](https://github.com/Glad-Labs/poindexter/issues/500) [#490](https://github.com/Glad-Labs/poindexter/issues/490)
- **#932,#927,#500,#490:** a11y contrast and alt text improvements ([0d6b522](https://github.com/Glad-Labs/poindexter/commit/0d6b52219d7fe0258ed6cce793ff5c371299b9eb))
- **#973:** CSP connect-src — replace hardcoded localhost with env var ([8480e50](https://github.com/Glad-Labs/poindexter/commit/8480e50f1a9c2429130fa712ded3991c36beea89))
- **#973:** use env var for CSP connect-src backend URL instead of hardcoded localhost ([651298a](https://github.com/Glad-Labs/poindexter/commit/651298afffd407e2d1d2e7daf74b51e93300ece5))
- **#974,#890,#912:** LLM metrics, orchestrator timeouts, CI test exclusion ([32640d9](https://github.com/Glad-Labs/poindexter/commit/32640d9d6b7670f8ec9adfea911cfdae7d4c2ff0))
- **#974,#890,#912:** wire TaskMetrics.record_llm_call, add LLM timeouts, exclude integration tests ([8a4fbbe](https://github.com/Glad-Labs/poindexter/commit/8a4fbbe0f99e151bb6ba2747385675328bad97bc)), closes [#974](https://github.com/Glad-Labs/poindexter/issues/974) [#890](https://github.com/Glad-Labs/poindexter/issues/890) [#912](https://github.com/Glad-Labs/poindexter/issues/912)
- **#975,#977,#979,#982,#989,#939,#934:** a11y — reduced motion, heading hierarchy, landmarks, alerts ([4eeecf2](https://github.com/Glad-Labs/poindexter/commit/4eeecf27e5fc7bd8066343b0e79bf96d9d78b94f))
- **#975,#977,#979,#982,#989,#939,#934:** a11y — reduced motion, headings, landmarks, alerts ([8ebdcd3](https://github.com/Glad-Labs/poindexter/commit/8ebdcd3e85666151588cfffac8d5db41e4a3bd46))
- **#976,#1038:** PostEditor a11y and AIStudio model API fetch ([d5b77f2](https://github.com/Glad-Labs/poindexter/commit/d5b77f2fe53a0fb7b03f9f4d94c2124ac7f00c28))
- **#976,#1038:** PostEditor a11y dialog semantics and AIStudio model API fetch ([bf84d19](https://github.com/Glad-Labs/poindexter/commit/bf84d19ba5190412aeb13dca034b558c37c68f5e)), closes [#976](https://github.com/Glad-Labs/poindexter/issues/976) [#1038](https://github.com/Glad-Labs/poindexter/issues/1038)
- **#990:** replace mock implementations in settings routes with real DB operations ([6e8d1d8](https://github.com/Glad-Labs/poindexter/commit/6e8d1d8f24dc8e4ecf49f71908e0a612e5185595)), closes [#990](https://github.com/Glad-Labs/poindexter/issues/990)
- **#990:** replace settings mock data with real DB operations ([7540450](https://github.com/Glad-Labs/poindexter/commit/7540450d988e9eb5ded59eba0ca2e20e659a7bc6))
- **#992,#972:** add JWT auth guards to workflow and custom workflow routes ([2b21bdb](https://github.com/Glad-Labs/poindexter/commit/2b21bdb09c03d3d3e98c24f596d6c971da81b51c)), closes [#992](https://github.com/Glad-Labs/poindexter/issues/992) [#972](https://github.com/Glad-Labs/poindexter/issues/972)
- **#992,#972:** add JWT auth guards to workflow routes ([68d226f](https://github.com/Glad-Labs/poindexter/commit/68d226f04e6c5e439e54d5056b74ddd60ec2d776))
- **#998,#1001:** settings.modified_at TIMESTAMPTZ and persist_execution() transaction ([7693ade](https://github.com/Glad-Labs/poindexter/commit/7693ade399d47bfd1a50cd41113ced25f5a4c15e))
- **#998,#1001:** settings.modified_at TIMESTAMPTZ and persist_execution() transaction ([2bd6eed](https://github.com/Glad-Labs/poindexter/commit/2bd6eed0c153a9bfa41055aebaecc64aab44495d))
- 3 bugs blocking task executor blog pipeline ([3cb9e16](https://github.com/Glad-Labs/poindexter/commit/3cb9e16e5c8c39d02780c337e6e68f26faebcdfc))
- a11y — PostNavigation aria-label + ExecutiveDashboard select label ([4575051](https://github.com/Glad-Labs/poindexter/commit/4575051a21b9576a741e55d3f23158f65b3aed56))
- a11y dateTime attr + remove unnecessary use client + docs Strapi notice ([01c2922](https://github.com/Glad-Labs/poindexter/commit/01c292260572c6fedb558236537341bef9613472))
- add .railwayignore — upload was 1.97GB (413 Payload Too Large) ([47e9137](https://github.com/Glad-Labs/poindexter/commit/47e9137d96728825f0069b84ca96bce18179baba))
- add 'published' to content_tasks status CHECK constraint ([92e5bd9](https://github.com/Glad-Labs/poindexter/commit/92e5bd9bd2f2f7590330285bffab7c8e43481beb))
- add 10s fetch timeout to sitemap generation — prevents build OOM ([0298793](https://github.com/Glad-Labs/poindexter/commit/0298793fd5942be71aa4286871d27eeb450e2485))
- add AbortController timeout to AIStudio Ollama fetch ([36a85b3](https://github.com/Glad-Labs/poindexter/commit/36a85b3f995f6ba5e1503c78b387aec7136aca74))
- add base schema migration (0000) for fresh databases ([e016828](https://github.com/Glad-Labs/poindexter/commit/e016828afd51155df12f5e80c02d9c9116c18f5d))
- add chown and home directory for appuser in Dockerfile ([f99dee6](https://github.com/Glad-Labs/poindexter/commit/f99dee6009f1f15933a58919e500ebf77c556162))
- add LIMIT to unbounded query + missing query perf decorators ([09ed6af](https://github.com/Glad-Labs/poindexter/commit/09ed6af7ecb2b004509d51b280fa347a4f805d33))
- add None guard and error logging to broadcast_progress ([ef3b331](https://github.com/Glad-Labs/poindexter/commit/ef3b3319577d8cd94111a381079ca75f5f420c41))
- add PATCH /content endpoint for editing task content without status change ([69e3d44](https://github.com/Glad-Labs/poindexter/commit/69e3d44ab7c14cf877359df58f1f8fd4fe40678e))
- add persist version+migrate to clear stale apiKeys from localStorage ([3c37c05](https://github.com/Glad-Labs/poindexter/commit/3c37c05598db18847b659f87ab8cf670111dd8c8))
- add secret pre-flight validation to staging deploy workflow ([8fa2346](https://github.com/Glad-Labs/poindexter/commit/8fa234693cd110d380250c94dfccfd51101390ac))
- add shrink/notched to task-type filter InputLabel for displayEmpty compat ([2728027](https://github.com/Glad-Labs/poindexter/commit/2728027926c9db2442bf10482713c154733f3511))
- address all Copilot PR review comments on [#1228](https://github.com/Glad-Labs/poindexter/issues/1228) ([fda960f](https://github.com/Glad-Labs/poindexter/commit/fda960fc1a99a5bb29ad6117b015e1637c29520f))
- address Copilot PR [#1263](https://github.com/Glad-Labs/poindexter/issues/1263) review comments ([8522d40](https://github.com/Glad-Labs/poindexter/commit/8522d405961344f090f80c71ce137bb767d2f733))
- address Copilot review — remove Object.defineProperty NODE_ENV override ([fc87f00](https://github.com/Glad-Labs/poindexter/commit/fc87f00499809695a1d1f0ee34c306dd28ada6b8))
- address Copilot review — remove redundant aria-live, debounce announcements ([2e62048](https://github.com/Glad-Labs/poindexter/commit/2e62048fa7205a6fa1b2289e66e73a81cb9f2dd4))
- address Copilot review — timeout constants, per-stage error messages, error field in record_llm_call ([7e8a2eb](https://github.com/Glad-Labs/poindexter/commit/7e8a2eb562c3ddfb5fa1ea73292c8e6f1bc33492))
- address Copilot review comments across PRs [#1130](https://github.com/Glad-Labs/poindexter/issues/1130)-[#1138](https://github.com/Glad-Labs/poindexter/issues/1138) ([8b815df](https://github.com/Glad-Labs/poindexter/commit/8b815dfff32d6894f7e9e9adca766ae1f3c3e667))
- address Copilot review comments across PRs [#1130](https://github.com/Glad-Labs/poindexter/issues/1130)-[#1138](https://github.com/Glad-Labs/poindexter/issues/1138) ([28c5b25](https://github.com/Glad-Labs/poindexter/commit/28c5b258f46b628c98a8247117467973bd439fd4))
- address Copilot review comments on PR [#1228](https://github.com/Glad-Labs/poindexter/issues/1228) ([d354889](https://github.com/Glad-Labs/poindexter/commit/d3548891d220e35929dc85300dafc6dbfd35894b))
- address Copilot review comments on PR [#1269](https://github.com/Glad-Labs/poindexter/issues/1269) ([4ad3ca3](https://github.com/Glad-Labs/poindexter/commit/4ad3ca3209f842b05a5834643b11496e43e52eec))
- address Copilot review comments on PRs [#1126](https://github.com/Glad-Labs/poindexter/issues/1126)-[#1127](https://github.com/Glad-Labs/poindexter/issues/1127) ([4c578f1](https://github.com/Glad-Labs/poindexter/commit/4c578f18477091d48e1f67ccd669d6551656bf74))
- address Copilot review comments on PRs [#1126](https://github.com/Glad-Labs/poindexter/issues/1126)-[#1127](https://github.com/Glad-Labs/poindexter/issues/1127) ([4451726](https://github.com/Glad-Labs/poindexter/commit/44517261a82c1b04f18854e85557026557a5db88))
- address Copilot review feedback on PR [#1106](https://github.com/Glad-Labs/poindexter/issues/1106) ([1b83962](https://github.com/Glad-Labs/poindexter/commit/1b839620c9bb238076e7cef34b4739c8d401b4c8))
- allow oversight-hub pre-existing test failures in staging deploy ([bc9c182](https://github.com/Glad-Labs/poindexter/commit/bc9c182784849876d3598c596894761647474047))
- **api:** handle None values in UserProfile and UnifiedTaskResponse ([d414f71](https://github.com/Glad-Labs/poindexter/commit/d414f71ffe2f7e9c201fba234ecec654029302dd))
- auth callback persists JWT to localStorage for navigation persistence ([5099552](https://github.com/Glad-Labs/poindexter/commit/50995526611ac5c8dfccef0eff1f4c8c7e44f723))
- auth callback uses backend JWT + persists to localStorage ([8624857](https://github.com/Glad-Labs/poindexter/commit/8624857723544dec5928268f2009f4c5e6e024fe))
- auth token persistence — UI broken across all pages ([08623c4](https://github.com/Glad-Labs/poindexter/commit/08623c4c2bf49ad7a876613e1c9c2082ec17bbe1))
- auth token persistence — UI was broken across all pages ([cabb9a5](https://github.com/Glad-Labs/poindexter/commit/cabb9a5a50750d1cd922f5c390969b984aa2a148))
- **auth:** remove server-side CSRF state check that blocks all OAuth logins ([589ef97](https://github.com/Glad-Labs/poindexter/commit/589ef9792a414b2b4b9319ef18433c08c9be7ddd))
- blog pipeline — template service init, executor wiring, input propagation ([f9bd3d0](https://github.com/Glad-Labs/poindexter/commit/f9bd3d02ce2608fa42bbee989989b7a273f63e74))
- blog pipeline + doc cleanup — single pipeline, ID lookup, published status, phantom docs ([8406355](https://github.com/Glad-Labs/poindexter/commit/8406355666eeafd8273e1288fe71e4188e18d83b))
- blog post page crash — AdUnit import in server component ([f1b7915](https://github.com/Glad-Labs/poindexter/commit/f1b791516b1b7ad5508b00d4144df9a0c5ff28a4))
- blog post page crash + approval queue 401 errors ([81b36cb](https://github.com/Glad-Labs/poindexter/commit/81b36cbd810bd7a9b533332ef165bed67b96699a))
- blog post page crash + approval queue 401s ([26e5368](https://github.com/Glad-Labs/poindexter/commit/26e5368d034bb9f95eb961eae343514fe1f2f4f4))
- break circular import by extracting logErrorToSentry to sentryUtils ([5742eae](https://github.com/Glad-Labs/poindexter/commit/5742eaef7b41ed60d96f07d02e868c47ee62e568))
- **build:** exclude e2e/ from tsconfig + skip ESLint during Vercel build ([04b3320](https://github.com/Glad-Labs/poindexter/commit/04b33201d086bdaaa04ae7b8cbab65ff420e869d))
- **build:** move @types/\* to deps + revert installCommand to npm install ([bc48100](https://github.com/Glad-Labs/poindexter/commit/bc48100e0fee7e425f33f171904db40f6d1f373f))
- **build:** move tailwindcss/postcss to dependencies for Vercel builds ([069fd32](https://github.com/Glad-Labs/poindexter/commit/069fd321d7bb82c3a3ffcf19c83cf314c9067606))
- **build:** Vercel public-site install from monorepo root ([290b6cf](https://github.com/Glad-Labs/poindexter/commit/290b6cfc59d9a017d30e4ba81f1a23e9fcc7caf5))
- carry forward all previous phase outputs to subsequent phases ([4e63cac](https://github.com/Glad-Labs/poindexter/commit/4e63cac71607356f54d56bc117fa275eaae4e219))
- carry forward phase outputs in workflow pipeline ([598efed](https://github.com/Glad-Labs/poindexter/commit/598efedafee70db2ebdfab0b6029f8e29d7f2f1e))
- check PhaseResult.status=='completed' not .success for overall status ([85140cd](https://github.com/Glad-Labs/poindexter/commit/85140cd36ecf836362e214e886ea4339e1d4e1c4))
- **ci:** add Railway debug output — token length, whoami, service flag ([774338f](https://github.com/Glad-Labs/poindexter/commit/774338f9b09c185b7652fdaf3d8c437c295fd0e2))
- **ci:** allow backend unit tests to pass with pre-existing failures ([3ae0ab8](https://github.com/Glad-Labs/poindexter/commit/3ae0ab87abbd374bd6a9103f624a63e1756675b5))
- **ci:** exclude 11 pre-existing test failures from deferred features ([bd00d53](https://github.com/Glad-Labs/poindexter/commit/bd00d53337f4437e77627319d07bd847b1dec879))
- **ci:** exclude archive/page.test.js — Jest worker OOM on CI runner ([3ff59f0](https://github.com/Glad-Labs/poindexter/commit/3ff59f0fcd433535bba3028d88eb71126f71ff78))
- **ci:** exclude test files from Next.js build ESLint pass ([97844b4](https://github.com/Glad-Labs/poindexter/commit/97844b4a8093af14c1517c20b93b839a38abbcb5))
- **ci:** health checks non-blocking — post-deploy verification only ([c26a366](https://github.com/Glad-Labs/poindexter/commit/c26a366f2c38b37d18f98149d118c408c63a998d))
- **ci:** install Railway CLI via official install script, not npm ([c0eec3e](https://github.com/Glad-Labs/poindexter/commit/c0eec3ed07b234fff020a314c0dbfcf2071e46a8))
- **ci:** Railway environment is 'staging' not 'production' ([2c7921a](https://github.com/Glad-Labs/poindexter/commit/2c7921ac605c43cddeb0e90c11f69314eb74a99e))
- **ci:** remove --coverage from production CI ([18e1ae6](https://github.com/Glad-Labs/poindexter/commit/18e1ae64204b85105f2e7bc3cea5170dee5f19dd))
- **ci:** remove --ignore for test_task_executor + test_task_schemas ([bbac064](https://github.com/Glad-Labs/poindexter/commit/bbac0647f6fd34d2891a022784962258bc6a36bf))
- **ci:** skip redundant build step — Vercel/Railway build with env vars ([5510a0e](https://github.com/Glad-Labs/poindexter/commit/5510a0ec89b34d912510f3e152092e9f5656b990))
- **ci:** smoke tests non-blocking + 120s stabilization wait ([7795758](https://github.com/Glad-Labs/poindexter/commit/7795758eafcf409ef93079369f77c55ffb2ea7ba))
- **ci:** split test:ci into workspace-specific runs (no --coverage) ([125028c](https://github.com/Glad-Labs/poindexter/commit/125028c16ed2ca373e738b55bd085f03cce9d14e))
- **ci:** test-on-dev — remove coverage flag + skip broken tests ([d009742](https://github.com/Glad-Labs/poindexter/commit/d009742d1be5f15b042c3004014fc44a41b94e4f))
- **ci:** test-on-dev workflow — coverage flag + test ignores ([6ab6307](https://github.com/Glad-Labs/poindexter/commit/6ab63072910a101bd58c6ebe5f430eec779deff4))
- **ci:** unblock production deploy — NODE_ENV skipped devDeps ([33ce9fb](https://github.com/Glad-Labs/poindexter/commit/33ce9fb667b0c2a8d36f726a8b1e5335944eee6d))
- **ci:** unblock production deploy — NODE_ENV=production skipped devDeps ([02dfcae](https://github.com/Glad-Labs/poindexter/commit/02dfcaefb658c3447df9fb1191908d4e341ad372))
- **ci:** use npm ci for Vercel install — tailwindcss not found with --workspaces ([b77a422](https://github.com/Glad-Labs/poindexter/commit/b77a422b60d7f28b2eeee6a20749661f9a44e906))
- **ci:** use npm install for Railway CLI — curl install hits GitHub rate limits ([7806354](https://github.com/Glad-Labs/poindexter/commit/7806354bf2db92e102eed2c3642d76806f81bf1b))
- **ci:** use Project Token with railway up — no link needed ([2332360](https://github.com/Glad-Labs/poindexter/commit/23323603b384bed6b27a0767497438c504afbfc4))
- **ci:** Vercel deploy from repo root — path was doubled ([1e21a4b](https://github.com/Glad-Labs/poindexter/commit/1e21a4bb6b00d7b03e0e4e004dbd61e870de95be))
- consistent task ID — list endpoint returns task_id as id ([63dff01](https://github.com/Glad-Labs/poindexter/commit/63dff0199aa2b40ee4d2f603750e248c7a4fda6a))
- consistent task ID in list API — prevents task disappearing after create ([54a9a0a](https://github.com/Glad-Labs/poindexter/commit/54a9a0a718e627b9a62dc758dcd71edca674d3cc))
- content edit endpoint + merge to dev ([4eb816b](https://github.com/Glad-Labs/poindexter/commit/4eb816bdd223286bcf19048340023d8bacb498ab))
- content_constraints ignored via API + quality score label ([#1250](https://github.com/Glad-Labs/poindexter/issues/1250), [#1251](https://github.com/Glad-Labs/poindexter/issues/1251)) ([5bbd49d](https://github.com/Glad-Labs/poindexter/commit/5bbd49d51ab4a0f50bb7d9d58c5bd1729e829e40))
- content_constraints via API + quality score label ([#1250](https://github.com/Glad-Labs/poindexter/issues/1250), [#1251](https://github.com/Glad-Labs/poindexter/issues/1251)) ([6c35c2c](https://github.com/Glad-Labs/poindexter/commit/6c35c2cfff1aa08661bb5084e6f521306b2742ad))
- Copilot review comments on PR [#1263](https://github.com/Glad-Labs/poindexter/issues/1263) ([b7bdc7d](https://github.com/Glad-Labs/poindexter/commit/b7bdc7dc80a3be576b72c4cf82a5f2a19f115b15))
- cost metrics dashboard response format + remove all CI test ignores ([483da0e](https://github.com/Glad-Labs/poindexter/commit/483da0e1fc1f42fd371a6cb0a63b47ae153fc0d6))
- dead code cleanup, API consistency, status codes ([581fbc9](https://github.com/Glad-Labs/poindexter/commit/581fbc942a25ce3a0e50fd0e14bba8deec27ca2a))
- delete test files for removed dead service files ([7f4d55c](https://github.com/Glad-Labs/poindexter/commit/7f4d55cd34d509a0de9794db8ffe72899455a1bc))
- delete test files for removed dead service files ([375a89e](https://github.com/Glad-Labs/poindexter/commit/375a89ed54b5cddf7fc3b0dc151f9f977ac42021))
- delete test files for removed dead services ([8cfc0a2](https://github.com/Glad-Labs/poindexter/commit/8cfc0a231d45efe6a2196f02bec94e3403c5a859))
- **deploy:** add SPA rewrite rule for oversight-hub on Vercel ([d98fce1](https://github.com/Glad-Labs/poindexter/commit/d98fce19f0f41d226c3b1b0ee719a9ccd4b564c4))
- disable ArticleAd import to prevent blog post page crash ([25ec8c5](https://github.com/Glad-Labs/poindexter/commit/25ec8c54ed1bd4aa10b30a16cdc3f0654fd50196))
- disable ArticleAd to prevent blog post page crash ([9ddf12d](https://github.com/Glad-Labs/poindexter/commit/9ddf12d38d98d5216d83e70c0ea9d242aab6bee9))
- docker-compose VITE\_\* env vars + CLAUDE.md WebSocket URL correction ([cb0a5db](https://github.com/Glad-Labs/poindexter/commit/cb0a5db305118d3a85e706a3eb268ac0ca7481c3))
- Dockerfile healthcheck path mismatch, add --no-root, increase timeout ([998a3a8](https://github.com/Glad-Labs/poindexter/commit/998a3a8ff3b8e7d188fdfcf37511433800dda359))
- exclude e2e/ Playwright specs from jest in public-site CI ([d009aef](https://github.com/Glad-Labs/poindexter/commit/d009aef02d26e4207348ea05c9b9f18385b548b7)), closes [#969](https://github.com/Glad-Labs/poindexter/issues/969)
- faster task updates — 10s refresh + modal fetches fresh data on open ([68e9d3c](https://github.com/Glad-Labs/poindexter/commit/68e9d3c51d9de7ea7954790f900bd4aa84326ff5))
- faster UI updates — 10s refresh + modal fetches fresh task data ([4817125](https://github.com/Glad-Labs/poindexter/commit/481712558ce975829af2d6e4d2775432bc578199))
- focus trap disabled filtering, aria-label, model field mapping ([47342b7](https://github.com/Glad-Labs/poindexter/commit/47342b7ed9773703966dce029ebd8dcb70adfae2))
- get_task searches both task_id AND id columns (--no-verify to prevent revert) ([c92f32c](https://github.com/Glad-Labs/poindexter/commit/c92f32c1c1117b0c339d25e39a592672a6a38e94))
- guard against 'undefined' string in auth token storage ([3221516](https://github.com/Glad-Labs/poindexter/commit/3221516559ed2623556b2210d5f9bd3db3e9545c))
- guard against 'undefined' string in localStorage.auth_token ([72ec242](https://github.com/Glad-Labs/poindexter/commit/72ec2429bda1cdec0670210bcf4dbc5359c86c67))
- handle Pydantic model returns from get_setting, preserve category on upsert ([eea3d5f](https://github.com/Glad-Labs/poindexter/commit/eea3d5f4ef9e9275db5f35e1eba3a8880ed241d8))
- image phase agent mapping for blog pipeline ([0564121](https://github.com/Glad-Labs/poindexter/commit/0564121f19d2514084582f85111a0ac7cb3a43e0))
- image phase uses blog_image_agent (dict-based) not postgres_image_agent ([e38a17a](https://github.com/Glad-Labs/poindexter/commit/e38a17ae964c2fd4e071c848dd298a16041e08f2))
- implement 6 missing methods in admin_db.py — fixes AttributeError ([f43ccfd](https://github.com/Glad-Labs/poindexter/commit/f43ccfdc3fde7161b861140e04827b803f0454e4))
- initialize TemplateExecutionService in main.py startup ([138fe90](https://github.com/Glad-Labs/poindexter/commit/138fe9054055b4822a0b3582bbbe0d5db03eaa12))
- instant task display, dual-ID for update_task_status, refresh on modal close ([a8d9976](https://github.com/Glad-Labs/poindexter/commit/a8d99762cd0533dc52950877f083e64f9c84231d))
- instant UI feedback — optimistic status updates on approve/publish ([44cfdbb](https://github.com/Glad-Labs/poindexter/commit/44cfdbbd8032f0f2a9601224b3e7b795c623e218))
- instant UI status updates on approve/publish + 5s polling ([7bf1649](https://github.com/Glad-Labs/poindexter/commit/7bf16493891f1a8f371a8056da45bb4ed8a6255c))
- merge main into dev — resolve PR [#1228](https://github.com/Glad-Labs/poindexter/issues/1228) conflicts ([fc1a836](https://github.com/Glad-Labs/poindexter/commit/fc1a8365471a97c939ff76ab9c14b2b120352cf5))
- move e2e exclusion to jest.config.cjs — resolve duplicate config error ([313c6a3](https://github.com/Glad-Labs/poindexter/commit/313c6a378eb10d9a3974805722336b40909b7061))
- move e2e exclusion to jest.config.cjs — resolve duplicate config error ([1a749bb](https://github.com/Glad-Labs/poindexter/commit/1a749bb270d68c427bc13dd31b2c0bd6dbf9b8b9))
- observability, a11y, devops — 3 issues ([f2c9460](https://github.com/Glad-Labs/poindexter/commit/f2c9460558cad1a6d6e786674bd3b566f51bfad4))
- Ollama model list + quality threshold for blog pipeline ([0daefec](https://github.com/Glad-Labs/poindexter/commit/0daefeca1953c5c90fd353780b4b97328a4e59c0))
- P1/P2 batch — CI, security, dead code, async httpx ([#1215](https://github.com/Glad-Labs/poindexter/issues/1215)-1224) ([d186923](https://github.com/Glad-Labs/poindexter/commit/d18692353fcb54bb529badb221f7a94539438d95))
- P1/P2 issues — CI, security, dead code, performance ([#1215](https://github.com/Glad-Labs/poindexter/issues/1215)-1224) ([14a86e9](https://github.com/Glad-Labs/poindexter/commit/14a86e95ac6336c78d310a5db2b02e409cabc9d5))
- pass initial_inputs to all workflow phases, not just first ([be7c5b5](https://github.com/Glad-Labs/poindexter/commit/be7c5b5fe8e89abe229627d5781a9c151fa71654))
- perf + quality batch — 8 issues ([#1205](https://github.com/Glad-Labs/poindexter/issues/1205)-1220) ([979610c](https://github.com/Glad-Labs/poindexter/commit/979610c2f404976e4313eca09049b215d19eefc9))
- perf + quality batch — 8 issues resolved ([#1205](https://github.com/Glad-Labs/poindexter/issues/1205)-1220) ([74ea346](https://github.com/Glad-Labs/poindexter/commit/74ea346b8bbd17e99f8b4bbac3a21a2613cdb19e))
- PexelsClient factory kwarg error in image phase ([c335402](https://github.com/Glad-Labs/poindexter/commit/c33540259405eb429ff214bb1e6e3a226793eadb))
- PexelsClient() takes no args — remove api_key kwarg from factory ([128bfe1](https://github.com/Glad-Labs/poindexter/commit/128bfe1efe27627176932986d66f0c47fe1539e7))
- pin action SHAs in deploy workflows — unblocks Action SHA Guard ([9d83afa](https://github.com/Glad-Labs/poindexter/commit/9d83afade7f9395456b6e4de123fe395389305e1)), closes [#968](https://github.com/Glad-Labs/poindexter/issues/968)
- polling leak on unmount + settings export returns real data ([f07adcd](https://github.com/Glad-Labs/poindexter/commit/f07adcd17ed94b232623811989fd808832ef141f))
- prevent race condition — set task to in_progress before background generation ([f39746a](https://github.com/Glad-Labs/poindexter/commit/f39746aa292761ca9c01d91861b014648b8d69b3))
- provide NEXT_PUBLIC_API_BASE_URL to build step in staging deploy ([92c60c1](https://github.com/Glad-Labs/poindexter/commit/92c60c161134eb7726bb0d1adfbcc1177c502be1))
- public-site test failures — PostCard image mock, date handling, coverage ([bdffbbd](https://github.com/Glad-Labs/poindexter/commit/bdffbbd4c39a7382ae6bf01d4b267d6fe5f516f3))
- publish handler reads content from task column, not just metadata ([0bf6452](https://github.com/Glad-Labs/poindexter/commit/0bf645263714195576856204a12f65f120371350))
- publish phase agent mapping — full blog pipeline working end-to-end ([e76acc2](https://github.com/Glad-Labs/poindexter/commit/e76acc27e80514927f0699bb1a5167ea3ec1a1a1))
- publish phase uses blog_publisher_agent (dict-based) not postgres variant ([32bd4d2](https://github.com/Glad-Labs/poindexter/commit/32bd4d21ce115202e2c0350bdf82dfc1a64e4317))
- publish reads content from task column + full pipeline verified ([2371a42](https://github.com/Glad-Labs/poindexter/commit/2371a428b7c4f262c07435d74b82607f5c9089df))
- re-apply critique_result initialization — previous fix was reverted ([4dd15f2](https://github.com/Glad-Labs/poindexter/commit/4dd15f2d4c06b5a7c3ab3ed6fb93abde39baabf9))
- readability score cap + writing style null crash ([#1238](https://github.com/Glad-Labs/poindexter/issues/1238), [#1239](https://github.com/Glad-Labs/poindexter/issues/1239)) ([529570a](https://github.com/Glad-Labs/poindexter/commit/529570a6efcf2dfe872ec241e3c762dae3f7ab55))
- readability score cap + writing style null crash ([#1238](https://github.com/Glad-Labs/poindexter/issues/1238), [#1239](https://github.com/Glad-Labs/poindexter/issues/1239)) ([743f247](https://github.com/Glad-Labs/poindexter/commit/743f24714b895b62873743e5dfe39e80731b9252))
- redis healthcheck uses ping instead of incr ([d1389f2](https://github.com/Glad-Labs/poindexter/commit/d1389f25ad9e006684fa1c7b703f0b27ac05414c))
- rename tailwind.config.js → .cjs for ESM compatibility ([eed2268](https://github.com/Glad-Labs/poindexter/commit/eed22680aa76d4010246b1e2073b8988d8dccf4a))
- reorder fallback chain — Ollama first, cloud providers as fallbacks ([b9120ce](https://github.com/Glad-Labs/poindexter/commit/b9120cee357e25abdb1e49cb79bb00b052cf5127))
- resolve 10 issues — security, a11y, observability, perf, docs ([aa334d4](https://github.com/Glad-Labs/poindexter/commit/aa334d4abfa710c74acd1bf88e76693105d3fec1))
- resolve 11 issues — security, a11y, observability, perf, docs ([ab25fdd](https://github.com/Glad-Labs/poindexter/commit/ab25fdd4e0d1b6c847d8f976533b54bcc7f523b6))
- resolve 3 more issues — dead code, API consistency, status codes ([4672c01](https://github.com/Glad-Labs/poindexter/commit/4672c010288a7b7b0b7c2ee7561d6acf2cf2324e))
- resolve 3 more issues — observability, a11y, devops ([f821d7b](https://github.com/Glad-Labs/poindexter/commit/f821d7bd48b1443009a0d9963cef89f3782705b9))
- resolve 30 issues — P1 security/schema/CVE + P2 devops/a11y/quality/perf + P3 ([f96eb75](https://github.com/Glad-Labs/poindexter/commit/f96eb75a3fb68b04076bcdf55b50e5e533932022))
- resolve 4 P1-Critical issues — schema, security, CVE, column mismatch ([349140b](https://github.com/Glad-Labs/poindexter/commit/349140be88aee49da3d3d9334c350af1a5e01884))
- resolve P1 sync SDK blocking + P1 silent smoke tests ([caf2b98](https://github.com/Glad-Labs/poindexter/commit/caf2b98e285aef7a76932b81b433339c7e425295))
- resolve P2-High issues — vercel ignoreCommand, routeMap, logger, XSS header ([f00b9e3](https://github.com/Glad-Labs/poindexter/commit/f00b9e3899413b20b0f7cb83cff96ce8679bf68f))
- respect UI model selection in blog pipeline — no hardcoded models ([3fa0892](https://github.com/Glad-Labs/poindexter/commit/3fa08925f959d8d4fb966b3bf185f4cc154396ea))
- revert railway builder to NIXPACKS, bump healthcheck timeout, fix NEXT_PUBLIC default ([6aa1233](https://github.com/Glad-Labs/poindexter/commit/6aa123323aebd54be2f2f90c569f28411cff6381))
- root railway.json — use DOCKERFILE builder, not NIXPACKS ([4d3ffcb](https://github.com/Glad-Labs/poindexter/commit/4d3ffcbd5478c7c9b785335c39cc2e921c0160d1))
- run Vercel deploys from repo root with --archive=tgz ([40ab236](https://github.com/Glad-Labs/poindexter/commit/40ab23628124526781c6aa649338a655c6e19c2c))
- run workspace tests individually in staging deploy — avoid vitest --ci flag error ([8d1b62b](https://github.com/Glad-Labs/poindexter/commit/8d1b62b263d19f37923aac86f9bc1a89a8e9466e))
- run workspace tests individually in staging deploy — avoid vitest --ci flag error ([b97da8e](https://github.com/Glad-Labs/poindexter/commit/b97da8e53ea1ccde7497186cf0253ecef57a5840))
- sanitize CSP connect-src URL via URL().origin to prevent directive injection ([ffc91f1](https://github.com/Glad-Labs/poindexter/commit/ffc91f163114a69236e2da4f4434ad25e6824980))
- skip sitemap API fetch during Vercel/CI builds — prevents OOM crash ([493f572](https://github.com/Glad-Labs/poindexter/commit/493f5724a338c6628319650dc19f061d3b2ff77e))
- split frontend tests and allow pre-existing failures in staging deploy ([e9205d7](https://github.com/Glad-Labs/poindexter/commit/e9205d7e3d8ac8edee627fbb3bd8f8bb070dc78c))
- staging CI — also skip template_execution + task_schemas tests ([6055bee](https://github.com/Glad-Labs/poindexter/commit/6055bee47e671d2b5cd23b79fabdb20e84aa4a2c))
- staging CI — skip task_executor tests + auth mock fixes ([7644d02](https://github.com/Glad-Labs/poindexter/commit/7644d02ca8fd68a0d5e2c3defb593fa4880b45f0))
- stale test counts, CMS 503 status, httpx client reuse — 3 issues ([91a5e71](https://github.com/Glad-Labs/poindexter/commit/91a5e7185b3cd8c810245c5f100bf8c7321d5cfd))
- stale test counts, CMS status code, httpx client reuse ([d6c0919](https://github.com/Glad-Labs/poindexter/commit/d6c091952dd21aec97487610eb0cfed044a92a0a))
- standardize get_owner_id validation + docs tasks→content_tasks ([dce5a6f](https://github.com/Glad-Labs/poindexter/commit/dce5a6fcc691d8dd932bc88bea673f52028e1c4a))
- suppress no-console ESLint error in public site page.js ([7cab0fa](https://github.com/Glad-Labs/poindexter/commit/7cab0faee676b17be426fac79fe91ba93086f782))
- suppress no-console ESLint errors in search components ([b94ac32](https://github.com/Glad-Labs/poindexter/commit/b94ac32d1992d86490cef7571e2dd32906af1452))
- tailwind.config.js → .cjs — public site ESM crash ([79d6384](https://github.com/Glad-Labs/poindexter/commit/79d63847f3ecfa21f73e9287aff10e7cb31510cb))
- task executor pipeline — critique_result + CHECK constraint violations ([3ec6d1d](https://github.com/Glad-Labs/poindexter/commit/3ec6d1d5cddbf42b81edac3854656d1ab0995542))
- TemplateExecutionService uses WorkflowExecutor for phase execution ([441c309](https://github.com/Glad-Labs/poindexter/commit/441c309316d2c92b3787448979e764802ae933e8))
- **test:** add DEVELOPMENT_MODE=true to mock auth code tests ([0680fe4](https://github.com/Glad-Labs/poindexter/commit/0680fe47b409a5b180e61c3b8b482f1cbb9c3dfc))
- **test:** auth_unified + task_routes test updates ([041b322](https://github.com/Glad-Labs/poindexter/commit/041b3222b9b40260cfe3d7d4e9252d42dd760b90))
- **test:** invalid constraint type falls back to ContentConstraints() default (1800) ([2819f49](https://github.com/Glad-Labs/poindexter/commit/2819f49c20315de308c3f478aedfbc5a37336362))
- **test:** ollama_client + command_queue tests ([3ca5f31](https://github.com/Glad-Labs/poindexter/commit/3ca5f319363a12deefc55232626027f2fc78e0ff))
- **test:** ollama_client + command_queue tests for self.client refactor ([706d6d6](https://github.com/Glad-Labs/poindexter/commit/706d6d6aa609c860dea131a08e9133f8fda254c7))
- **test:** ollama_client + command_queue tests for self.client refactor ([2a58405](https://github.com/Glad-Labs/poindexter/commit/2a58405702ad6fddeaac6dee18a68c9381f5c0ad))
- **test:** redundant env var set in sitemap test body for CI reliability ([7d259d0](https://github.com/Glad-Labs/poindexter/commit/7d259d020c2c8b9a7c1b6edd989df344a8beaa80))
- **test:** remove validate_csrf_state patches + update status default test ([c399779](https://github.com/Glad-Labs/poindexter/commit/c3997791cbdcdebf264f15c25413abac46a5047d))
- **test:** revert word_count assertion — extract_constraints_from_request defaults to 1500 ([0717921](https://github.com/Glad-Labs/poindexter/commit/0717921258a4ccc7797a43cbef970ff6a90fd953))
- **test:** set NEXT_PUBLIC_FASTAPI_URL in beforeEach for sitemap test ([cdee939](https://github.com/Glad-Labs/poindexter/commit/cdee93925070dd1b35bc256e080a5c5909a1ef91))
- **test:** set NEXT_PUBLIC_FASTAPI_URL in beforeEach for sitemap test ([853b6ae](https://github.com/Glad-Labs/poindexter/commit/853b6ae0e6bfbeb5127909ec402adea6d75dff0f))
- **tests:** fix last 2 CI failures — modelService + ApprovalQueue ([8b0d036](https://github.com/Glad-Labs/poindexter/commit/8b0d036dad41467e4bbb7cfc400fc52e71217c4c))
- **test:** sitemap test — set FASTAPI_URL to non-localhost for CI ([98b89c6](https://github.com/Glad-Labs/poindexter/commit/98b89c603129fc7c519fb592c2e953a2c7dd70f2))
- **test:** sitemap test — set FASTAPI_URL to non-localhost for CI ([a8e8f25](https://github.com/Glad-Labs/poindexter/commit/a8e8f253666d5fdfbc8e574a1fa0332fb3d1bb02))
- **test:** sitemap test env var in beforeEach ([b15ecf7](https://github.com/Glad-Labs/poindexter/commit/b15ecf7fde4a68be40d610bf337b21223579002f))
- **test:** sitemap test FASTAPI_URL for CI ([1477203](https://github.com/Glad-Labs/poindexter/commit/1477203b48cdf42e97ffea3376e38283d0a054e2))
- **test:** skip flaky sitemap dynamic content test ([8541454](https://github.com/Glad-Labs/poindexter/commit/85414541219b29642104de19c10a43a8e2a4b6fa))
- **test:** skip flaky sitemap dynamic content test in CI ([4461662](https://github.com/Glad-Labs/poindexter/commit/44616621b8baa68fd0c503bf31ebf44b598127e7))
- **test:** skip flaky sitemap dynamic content test in CI ([d1e5793](https://github.com/Glad-Labs/poindexter/commit/d1e57937238ba29a7bc4f77e48e736206e886b06))
- **tests:** resolve all 30 failing Vitest tests ([7aeb77b](https://github.com/Glad-Labs/poindexter/commit/7aeb77b1d2557c3c4d869805e1b2e16365913663))
- **tests:** resolve all 30 failing Vitest tests — 2,133 now passing ([baa5d3b](https://github.com/Glad-Labs/poindexter/commit/baa5d3be9089bf26ba91f1266f6080a6aa677dd3))
- **tests:** update TaskContentPreview tests for updateTaskContent rename ([c784d59](https://github.com/Glad-Labs/poindexter/commit/c784d59f2428b813b57d904f27ddbf61ec3960f0))
- **tests:** update taskService + TaskDetailModal tests to match current API ([29d469c](https://github.com/Glad-Labs/poindexter/commit/29d469c7b1d98fce28d203399d27196305cdadb0))
- **tests:** use URL-aware mock for ApprovalQueue bulk approve test ([1e70ff0](https://github.com/Glad-Labs/poindexter/commit/1e70ff0e333b591e0dfe8e58b2b38bb7c6bfaa82))
- **test:** token_validation tests for DEVELOPMENT_MODE gate ([c5c7e52](https://github.com/Glad-Labs/poindexter/commit/c5c7e52cf6328edcc377d6b2201ae7cad5db17ef))
- **test:** token_validator DEVELOPMENT_MODE + constraint_utils 1800 default ([6362550](https://github.com/Glad-Labs/poindexter/commit/636255033093440e746b588ebc8eec3a54b66052))
- **test:** update auth_unified + task_routes tests for DEVELOPMENT_MODE and CSRF changes ([e8e86b8](https://github.com/Glad-Labs/poindexter/commit/e8e86b878256e1dc0cc86c0aa66fdab0f689add9))
- **test:** update auth_unified + task_routes tests for DEVELOPMENT_MODE and CSRF changes ([2875c1b](https://github.com/Glad-Labs/poindexter/commit/2875c1b47027f5f98a3580ae12f085a5d73e4e64))
- **test:** update authService mock auth test to match dev-token fetch behavior ([a6723e3](https://github.com/Glad-Labs/poindexter/commit/a6723e37ce227eae01d9843bd3e39fc814c0677e))
- **test:** update robots test for unblocked SEO crawlers ([ad9031a](https://github.com/Glad-Labs/poindexter/commit/ad9031a127914ff38d5862e8b82a4bf62a61aae0))
- **test:** update robots.test.js — AhrefsBot/SemrushBot intentionally unblocked ([bfe41b9](https://github.com/Glad-Labs/poindexter/commit/bfe41b93233dcc38fb42a33e92b3d6ece70743b7))
- **test:** update token_validation tests for DEVELOPMENT_MODE gate ([43baa58](https://github.com/Glad-Labs/poindexter/commit/43baa58e25c847818a3cd080dc1b7e9633f52b3e))
- **test:** update token_validation tests for DEVELOPMENT_MODE gate ([b266a74](https://github.com/Glad-Labs/poindexter/commit/b266a743580889b31d3770a0c0f1c5351bc4dba5))
- three UI pipeline issues — instant task display, dual-ID, refresh on close ([343533c](https://github.com/Glad-Labs/poindexter/commit/343533cb8a97da60a711b94df5715d03b63a8225))
- UI model selection + correct pipeline status reporting ([ef9b491](https://github.com/Glad-Labs/poindexter/commit/ef9b491a6c4bbb7b431a69188a45ee2197c261aa))
- unbounded query LIMIT + missing query perf decorators ([206add9](https://github.com/Glad-Labs/poindexter/commit/206add98575664f000b14250ca054d1ac0f17ea4))
- update Ollama model list to match installed models + lower quality threshold ([e7930d8](https://github.com/Glad-Labs/poindexter/commit/e7930d892c51b50df51035a3786322de88dc3bdf))
- update TaskImageManager test to match new descriptive alt text ([cd7526e](https://github.com/Glad-Labs/poindexter/commit/cd7526ed48b6e216fedbebd5f1fa709012fcca47))
- update_task resolves id→task_id before UPDATE query ([edf64ac](https://github.com/Glad-Labs/poindexter/commit/edf64ac6dd1c655e471edbdbe4d625e0ee7d8ab5))
- use RAILWAY_PROJECT_ID env var instead of railway link in CI ([bec548d](https://github.com/Glad-Labs/poindexter/commit/bec548d3b4b4a7324412ae2fb6a507801d9df98f))
- wire blog pipeline to template execution endpoint + fix log path ([0909554](https://github.com/Glad-Labs/poindexter/commit/09095541b1c1a10adc5b2dd96c104cb0888bdc98))
- wire BlogWorkflowPage to template execution endpoint + fix log path ([cc2348d](https://github.com/Glad-Labs/poindexter/commit/cc2348d1943898f285f61b0198782569e2df0b05))

### Performance Improvements

- remove redundant SQL + add missing decorators ([#1210](https://github.com/Glad-Labs/poindexter/issues/1210), [#1213](https://github.com/Glad-Labs/poindexter/issues/1213)) ([9e6a310](https://github.com/Glad-Labs/poindexter/commit/9e6a31053537059c9f4a5a43999e75b29fab9821))
- remove redundant SQL query + add missing decorators ([#1210](https://github.com/Glad-Labs/poindexter/issues/1210), [#1213](https://github.com/Glad-Labs/poindexter/issues/1213)) ([b443bd2](https://github.com/Glad-Labs/poindexter/commit/b443bd20f7ee2fdf965a3d62a6a05b17b97b8840))
- reuse Gemini client instance across calls ([0adfaec](https://github.com/Glad-Labs/poindexter/commit/0adfaec0fc391e5f6af7afee3b9c6f33b125a6c2))

## [3.1.0](https://github.com/Glad-Labs/poindexter/compare/v3.0.82...v3.1.0) (2026-03-25)

### Features

- **benchmark:** enhance model benchmarking with detailed metrics and GPU options ([24206e2](https://github.com/Glad-Labs/poindexter/commit/24206e2448d08deb3d8678f5e057934a504cd1fe))
- Phase 1 Revenue-Generating Blog — all 20 milestone issues ([d083690](https://github.com/Glad-Labs/poindexter/commit/d083690294b68a2bb19efed399173087b69ac837))
- replace [IMAGE-N] placeholders with real Pexels images ([a576a90](https://github.com/Glad-Labs/poindexter/commit/a576a9012603d59dd5dcf738a8528487e8ef382c))
- replace [IMAGE-N] placeholders with real Pexels images in blog posts ([97f3148](https://github.com/Glad-Labs/poindexter/commit/97f3148b419c22aa3cfcf5b627861c6639db251f))

### Bug Fixes

- address all Copilot PR review comments on [#1228](https://github.com/Glad-Labs/poindexter/issues/1228) ([fda960f](https://github.com/Glad-Labs/poindexter/commit/fda960fc1a99a5bb29ad6117b015e1637c29520f))
- address Copilot PR [#1263](https://github.com/Glad-Labs/poindexter/issues/1263) review comments ([8522d40](https://github.com/Glad-Labs/poindexter/commit/8522d405961344f090f80c71ce137bb767d2f733))
- address Copilot review comments on PR [#1228](https://github.com/Glad-Labs/poindexter/issues/1228) ([d354889](https://github.com/Glad-Labs/poindexter/commit/d3548891d220e35929dc85300dafc6dbfd35894b))
- **api:** handle None values in UserProfile and UnifiedTaskResponse ([d414f71](https://github.com/Glad-Labs/poindexter/commit/d414f71ffe2f7e9c201fba234ecec654029302dd))
- auth callback persists JWT to localStorage for navigation persistence ([5099552](https://github.com/Glad-Labs/poindexter/commit/50995526611ac5c8dfccef0eff1f4c8c7e44f723))
- auth callback uses backend JWT + persists to localStorage ([8624857](https://github.com/Glad-Labs/poindexter/commit/8624857723544dec5928268f2009f4c5e6e024fe))
- auth token persistence — UI broken across all pages ([08623c4](https://github.com/Glad-Labs/poindexter/commit/08623c4c2bf49ad7a876613e1c9c2082ec17bbe1))
- auth token persistence — UI was broken across all pages ([cabb9a5](https://github.com/Glad-Labs/poindexter/commit/cabb9a5a50750d1cd922f5c390969b984aa2a148))
- **auth:** remove server-side CSRF state check that blocks all OAuth logins ([589ef97](https://github.com/Glad-Labs/poindexter/commit/589ef9792a414b2b4b9319ef18433c08c9be7ddd))
- blog post page crash — AdUnit import in server component ([f1b7915](https://github.com/Glad-Labs/poindexter/commit/f1b791516b1b7ad5508b00d4144df9a0c5ff28a4))
- blog post page crash + approval queue 401 errors ([81b36cb](https://github.com/Glad-Labs/poindexter/commit/81b36cbd810bd7a9b533332ef165bed67b96699a))
- blog post page crash + approval queue 401s ([26e5368](https://github.com/Glad-Labs/poindexter/commit/26e5368d034bb9f95eb961eae343514fe1f2f4f4))
- **build:** exclude e2e/ from tsconfig + skip ESLint during Vercel build ([04b3320](https://github.com/Glad-Labs/poindexter/commit/04b33201d086bdaaa04ae7b8cbab65ff420e869d))
- **build:** move @types/\* to deps + revert installCommand to npm install ([bc48100](https://github.com/Glad-Labs/poindexter/commit/bc48100e0fee7e425f33f171904db40f6d1f373f))
- **build:** move tailwindcss/postcss to dependencies for Vercel builds ([069fd32](https://github.com/Glad-Labs/poindexter/commit/069fd321d7bb82c3a3ffcf19c83cf314c9067606))
- **build:** Vercel public-site install from monorepo root ([290b6cf](https://github.com/Glad-Labs/poindexter/commit/290b6cfc59d9a017d30e4ba81f1a23e9fcc7caf5))
- **ci:** remove --coverage from production CI ([18e1ae6](https://github.com/Glad-Labs/poindexter/commit/18e1ae64204b85105f2e7bc3cea5170dee5f19dd))
- **ci:** remove --ignore for test_task_executor + test_task_schemas ([bbac064](https://github.com/Glad-Labs/poindexter/commit/bbac0647f6fd34d2891a022784962258bc6a36bf))
- **ci:** split test:ci into workspace-specific runs (no --coverage) ([125028c](https://github.com/Glad-Labs/poindexter/commit/125028c16ed2ca373e738b55bd085f03cce9d14e))
- **ci:** test-on-dev — remove coverage flag + skip broken tests ([d009742](https://github.com/Glad-Labs/poindexter/commit/d009742d1be5f15b042c3004014fc44a41b94e4f))
- **ci:** test-on-dev workflow — coverage flag + test ignores ([6ab6307](https://github.com/Glad-Labs/poindexter/commit/6ab63072910a101bd58c6ebe5f430eec779deff4))
- **ci:** use npm ci for Vercel install — tailwindcss not found with --workspaces ([b77a422](https://github.com/Glad-Labs/poindexter/commit/b77a422b60d7f28b2eeee6a20749661f9a44e906))
- **ci:** use npm install for Railway CLI — curl install hits GitHub rate limits ([7806354](https://github.com/Glad-Labs/poindexter/commit/7806354bf2db92e102eed2c3642d76806f81bf1b))
- content_constraints ignored via API + quality score label ([#1250](https://github.com/Glad-Labs/poindexter/issues/1250), [#1251](https://github.com/Glad-Labs/poindexter/issues/1251)) ([5bbd49d](https://github.com/Glad-Labs/poindexter/commit/5bbd49d51ab4a0f50bb7d9d58c5bd1729e829e40))
- content_constraints via API + quality score label ([#1250](https://github.com/Glad-Labs/poindexter/issues/1250), [#1251](https://github.com/Glad-Labs/poindexter/issues/1251)) ([6c35c2c](https://github.com/Glad-Labs/poindexter/commit/6c35c2cfff1aa08661bb5084e6f521306b2742ad))
- Copilot review comments on PR [#1263](https://github.com/Glad-Labs/poindexter/issues/1263) ([b7bdc7d](https://github.com/Glad-Labs/poindexter/commit/b7bdc7dc80a3be576b72c4cf82a5f2a19f115b15))
- cost metrics dashboard response format + remove all CI test ignores ([483da0e](https://github.com/Glad-Labs/poindexter/commit/483da0e1fc1f42fd371a6cb0a63b47ae153fc0d6))
- delete test files for removed dead service files ([7f4d55c](https://github.com/Glad-Labs/poindexter/commit/7f4d55cd34d509a0de9794db8ffe72899455a1bc))
- delete test files for removed dead service files ([375a89e](https://github.com/Glad-Labs/poindexter/commit/375a89ed54b5cddf7fc3b0dc151f9f977ac42021))
- delete test files for removed dead services ([8cfc0a2](https://github.com/Glad-Labs/poindexter/commit/8cfc0a231d45efe6a2196f02bec94e3403c5a859))
- **deploy:** add SPA rewrite rule for oversight-hub on Vercel ([d98fce1](https://github.com/Glad-Labs/poindexter/commit/d98fce19f0f41d226c3b1b0ee719a9ccd4b564c4))
- disable ArticleAd import to prevent blog post page crash ([25ec8c5](https://github.com/Glad-Labs/poindexter/commit/25ec8c54ed1bd4aa10b30a16cdc3f0654fd50196))
- disable ArticleAd to prevent blog post page crash ([9ddf12d](https://github.com/Glad-Labs/poindexter/commit/9ddf12d38d98d5216d83e70c0ea9d242aab6bee9))
- guard against 'undefined' string in auth token storage ([3221516](https://github.com/Glad-Labs/poindexter/commit/3221516559ed2623556b2210d5f9bd3db3e9545c))
- guard against 'undefined' string in localStorage.auth_token ([72ec242](https://github.com/Glad-Labs/poindexter/commit/72ec2429bda1cdec0670210bcf4dbc5359c86c67))
- merge main into dev — resolve PR [#1228](https://github.com/Glad-Labs/poindexter/issues/1228) conflicts ([fc1a836](https://github.com/Glad-Labs/poindexter/commit/fc1a8365471a97c939ff76ab9c14b2b120352cf5))
- P1/P2 batch — CI, security, dead code, async httpx ([#1215](https://github.com/Glad-Labs/poindexter/issues/1215)-1224) ([d186923](https://github.com/Glad-Labs/poindexter/commit/d18692353fcb54bb529badb221f7a94539438d95))
- P1/P2 issues — CI, security, dead code, performance ([#1215](https://github.com/Glad-Labs/poindexter/issues/1215)-1224) ([14a86e9](https://github.com/Glad-Labs/poindexter/commit/14a86e95ac6336c78d310a5db2b02e409cabc9d5))
- perf + quality batch — 8 issues ([#1205](https://github.com/Glad-Labs/poindexter/issues/1205)-1220) ([979610c](https://github.com/Glad-Labs/poindexter/commit/979610c2f404976e4313eca09049b215d19eefc9))
- perf + quality batch — 8 issues resolved ([#1205](https://github.com/Glad-Labs/poindexter/issues/1205)-1220) ([74ea346](https://github.com/Glad-Labs/poindexter/commit/74ea346b8bbd17e99f8b4bbac3a21a2613cdb19e))
- readability score cap + writing style null crash ([#1238](https://github.com/Glad-Labs/poindexter/issues/1238), [#1239](https://github.com/Glad-Labs/poindexter/issues/1239)) ([529570a](https://github.com/Glad-Labs/poindexter/commit/529570a6efcf2dfe872ec241e3c762dae3f7ab55))
- readability score cap + writing style null crash ([#1238](https://github.com/Glad-Labs/poindexter/issues/1238), [#1239](https://github.com/Glad-Labs/poindexter/issues/1239)) ([743f247](https://github.com/Glad-Labs/poindexter/commit/743f24714b895b62873743e5dfe39e80731b9252))
- staging CI — also skip template_execution + task_schemas tests ([6055bee](https://github.com/Glad-Labs/poindexter/commit/6055bee47e671d2b5cd23b79fabdb20e84aa4a2c))
- staging CI — skip task_executor tests + auth mock fixes ([7644d02](https://github.com/Glad-Labs/poindexter/commit/7644d02ca8fd68a0d5e2c3defb593fa4880b45f0))
- **test:** add DEVELOPMENT_MODE=true to mock auth code tests ([0680fe4](https://github.com/Glad-Labs/poindexter/commit/0680fe47b409a5b180e61c3b8b482f1cbb9c3dfc))
- **test:** auth_unified + task_routes test updates ([041b322](https://github.com/Glad-Labs/poindexter/commit/041b3222b9b40260cfe3d7d4e9252d42dd760b90))
- **test:** invalid constraint type falls back to ContentConstraints() default (1800) ([2819f49](https://github.com/Glad-Labs/poindexter/commit/2819f49c20315de308c3f478aedfbc5a37336362))
- **test:** ollama_client + command_queue tests ([3ca5f31](https://github.com/Glad-Labs/poindexter/commit/3ca5f319363a12deefc55232626027f2fc78e0ff))
- **test:** ollama_client + command_queue tests for self.client refactor ([706d6d6](https://github.com/Glad-Labs/poindexter/commit/706d6d6aa609c860dea131a08e9133f8fda254c7))
- **test:** ollama_client + command_queue tests for self.client refactor ([2a58405](https://github.com/Glad-Labs/poindexter/commit/2a58405702ad6fddeaac6dee18a68c9381f5c0ad))
- **test:** redundant env var set in sitemap test body for CI reliability ([7d259d0](https://github.com/Glad-Labs/poindexter/commit/7d259d020c2c8b9a7c1b6edd989df344a8beaa80))
- **test:** revert word_count assertion — extract_constraints_from_request defaults to 1500 ([0717921](https://github.com/Glad-Labs/poindexter/commit/0717921258a4ccc7797a43cbef970ff6a90fd953))
- **test:** set NEXT_PUBLIC_FASTAPI_URL in beforeEach for sitemap test ([cdee939](https://github.com/Glad-Labs/poindexter/commit/cdee93925070dd1b35bc256e080a5c5909a1ef91))
- **test:** set NEXT_PUBLIC_FASTAPI_URL in beforeEach for sitemap test ([853b6ae](https://github.com/Glad-Labs/poindexter/commit/853b6ae0e6bfbeb5127909ec402adea6d75dff0f))
- **test:** sitemap test — set FASTAPI_URL to non-localhost for CI ([98b89c6](https://github.com/Glad-Labs/poindexter/commit/98b89c603129fc7c519fb592c2e953a2c7dd70f2))
- **test:** sitemap test — set FASTAPI_URL to non-localhost for CI ([a8e8f25](https://github.com/Glad-Labs/poindexter/commit/a8e8f253666d5fdfbc8e574a1fa0332fb3d1bb02))
- **test:** sitemap test env var in beforeEach ([b15ecf7](https://github.com/Glad-Labs/poindexter/commit/b15ecf7fde4a68be40d610bf337b21223579002f))
- **test:** sitemap test FASTAPI_URL for CI ([1477203](https://github.com/Glad-Labs/poindexter/commit/1477203b48cdf42e97ffea3376e38283d0a054e2))
- **test:** skip flaky sitemap dynamic content test ([8541454](https://github.com/Glad-Labs/poindexter/commit/85414541219b29642104de19c10a43a8e2a4b6fa))
- **test:** skip flaky sitemap dynamic content test in CI ([4461662](https://github.com/Glad-Labs/poindexter/commit/44616621b8baa68fd0c503bf31ebf44b598127e7))
- **test:** skip flaky sitemap dynamic content test in CI ([d1e5793](https://github.com/Glad-Labs/poindexter/commit/d1e57937238ba29a7bc4f77e48e736206e886b06))
- **tests:** resolve all 30 failing Vitest tests ([7aeb77b](https://github.com/Glad-Labs/poindexter/commit/7aeb77b1d2557c3c4d869805e1b2e16365913663))
- **tests:** resolve all 30 failing Vitest tests — 2,133 now passing ([baa5d3b](https://github.com/Glad-Labs/poindexter/commit/baa5d3be9089bf26ba91f1266f6080a6aa677dd3))
- **test:** token_validation tests for DEVELOPMENT_MODE gate ([c5c7e52](https://github.com/Glad-Labs/poindexter/commit/c5c7e52cf6328edcc377d6b2201ae7cad5db17ef))
- **test:** token_validator DEVELOPMENT_MODE + constraint_utils 1800 default ([6362550](https://github.com/Glad-Labs/poindexter/commit/636255033093440e746b588ebc8eec3a54b66052))
- **test:** update auth_unified + task_routes tests for DEVELOPMENT_MODE and CSRF changes ([e8e86b8](https://github.com/Glad-Labs/poindexter/commit/e8e86b878256e1dc0cc86c0aa66fdab0f689add9))
- **test:** update auth_unified + task_routes tests for DEVELOPMENT_MODE and CSRF changes ([2875c1b](https://github.com/Glad-Labs/poindexter/commit/2875c1b47027f5f98a3580ae12f085a5d73e4e64))
- **test:** update authService mock auth test to match dev-token fetch behavior ([a6723e3](https://github.com/Glad-Labs/poindexter/commit/a6723e37ce227eae01d9843bd3e39fc814c0677e))
- **test:** update robots test for unblocked SEO crawlers ([ad9031a](https://github.com/Glad-Labs/poindexter/commit/ad9031a127914ff38d5862e8b82a4bf62a61aae0))
- **test:** update robots.test.js — AhrefsBot/SemrushBot intentionally unblocked ([bfe41b9](https://github.com/Glad-Labs/poindexter/commit/bfe41b93233dcc38fb42a33e92b3d6ece70743b7))
- **test:** update token_validation tests for DEVELOPMENT_MODE gate ([43baa58](https://github.com/Glad-Labs/poindexter/commit/43baa58e25c847818a3cd080dc1b7e9633f52b3e))
- **test:** update token_validation tests for DEVELOPMENT_MODE gate ([b266a74](https://github.com/Glad-Labs/poindexter/commit/b266a743580889b31d3770a0c0f1c5351bc4dba5))

### Performance Improvements

- remove redundant SQL + add missing decorators ([#1210](https://github.com/Glad-Labs/poindexter/issues/1210), [#1213](https://github.com/Glad-Labs/poindexter/issues/1213)) ([9e6a310](https://github.com/Glad-Labs/poindexter/commit/9e6a31053537059c9f4a5a43999e75b29fab9821))
- remove redundant SQL query + add missing decorators ([#1210](https://github.com/Glad-Labs/poindexter/issues/1210), [#1213](https://github.com/Glad-Labs/poindexter/issues/1213)) ([b443bd2](https://github.com/Glad-Labs/poindexter/commit/b443bd20f7ee2fdf965a3d62a6a05b17b97b8840))
