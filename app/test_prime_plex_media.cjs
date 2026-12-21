// Production page scripts in an offline DOM model. No provider/network access.
// Usage: node test_prime_plex_media.cjs <python executable>
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const vm = require('node:vm');
const scripts = JSON.parse(execFileSync(process.argv[2] || 'python', ['media_fixture_scripts.py'],
  {cwd: __dirname, encoding: 'utf8'}));
let checks = 0;

function fixture(options = {}) {
  const location = new URL(options.url || 'https://www.primevideo.com/detail/fixture');
  const bounds = options.bounds || {left:0, top:0, width:1280, height:720};
  const document = {readyState:'complete', style:{}, documentElement:{style:{}}, body:{style:{}},
    fullscreenElement:null, activeElement: options.editing ? {tagName:'INPUT'} : {tagName:'BODY'}};
  const parent = {classList:options.plexFull ? ['Player-fullPlayerContainer-fixture'] : ['Player-miniPlayer-fixture'],
    parentElement:null};
  const video = {
    tagName:'VIDEO', ownerDocument:document, parentElement:parent, paused:!!options.paused,
    ended:false, currentTime:30, duration:120, playbackRate:1, error:null, readyState:4,
    seeking:false, videoWidth:1920, videoHeight:1080,
    seekable:{length: options.live ? 0 : 1, start:()=>0, end:()=>120},
    getBoundingClientRect:()=>({...bounds, x:bounds.left, y:bounds.top}),
    getVideoPlaybackQuality:()=>({droppedVideoFrames:0, totalVideoFrames:0}),
    checkVisibility:()=>!options.hidden, addEventListener:()=>{},
    play:async function(){this.paused=false;}, pause:function(){this.paused=true;}
  };
  document.querySelectorAll = selector => options.noVideo ? [] : [video];
  document.exitFullscreen = async () => {document.fullscreenElement = null;};
  if (options.fullscreen) document.fullscreenElement={contains:node=>node===video};
  const context = vm.createContext({location, document, innerWidth:1280, innerHeight:720,
    devicePixelRatio:1, performance:{timeOrigin:100}, getComputedStyle:()=>({objectFit:'contain'})});
  const run = script => vm.runInContext('(async()=>{'+script+'})()', context);
  return {run, video, document};
}

async function stateCase(options, expected, expectedControl = expected) {
  const f = fixture(options);
  const state = await f.run(scripts.state);
  assert.equal(state.title_player || false, expected);
  assert.equal(state.can_control || false, expectedControl);
  assert.equal(state.can_seek || false, expectedControl && !options.live);
  checks++;
  return {f, state};
}

(async()=>{
  for (const url of ['https://www.primevideo.com/detail/example',
    'https://www.primevideo.com/-/en/detail/example',
    'https://www.amazon.com/gp/video/detail/example',
    'https://www.amazon.co.uk/gp/video/detail/example',
    'https://www.amazon.de/hz/video/detail/example',
    'https://www.amazon.co.jp/gp/video/detail/example']) {
    await stateCase({url}, true);
  }
  await stateCase({url:'https://www.primevideo.com/'}, false);
  await stateCase({url:'https://www.primevideo.com/storefront'}, false);
  await stateCase({bounds:{left:0, top:0, width:1280, height:400}}, false); // detail hero
  await stateCase({bounds:{left:900, top:500, width:320, height:180}}, false); // mini player
  await stateCase({hidden:true}, false);
  await stateCase({noVideo:true}, false);
  await stateCase({url:'https://www.amazon.com/dp/example', fullscreen:true}, false);
  await stateCase({url:'https://www.amazon.com/ap/signin', fullscreen:true}, false);
  await stateCase({url:'https://primevideo.com.evil.test/detail/example', fullscreen:true}, false);
  await stateCase({url:'https://www.primevideo.com/', fullscreen:true}, true); // explicit full player
  await stateCase({editing:true}, true, false);
  await stateCase({live:true}, true);

  // Plex plays over its existing hash route: /#!/ alone is not a title signal.
  for (const hash of ['#!/', '#!/server/fixture/details', '#!/discover', '#!/player']) {
    await stateCase({url:'https://app.plex.tv/desktop/'+hash, plexFull:true}, true);
    await stateCase({url:'https://app.plex.tv/desktop/'+hash}, false);
  }
  await stateCase({url:'https://app.plex.tv/desktop/', plexFull:true,
    bounds:{left:900, top:500, width:320, height:180}}, false);
  await stateCase({url:'https://app.plex.tv/desktop/', fullscreen:true}, true);
  await stateCase({url:'https://app.plex.tv/desktop/', plexFull:true, editing:true}, true, false);
  await stateCase({url:'https://app.plex.tv/desktop/', plexFull:true, live:true}, true);
  await stateCase({url:'https://plex.tv/auth', plexFull:true}, false);
  await stateCase({url:'https://app.plex.tv.evil.test/desktop/', plexFull:true}, false);
  await stateCase({url:'https://evil.app.plex.tv/desktop/', plexFull:true}, false);
  await stateCase({url:'http://app.plex.tv/desktop/', plexFull:true}, false);

  // Jellyfin: only the saved server's web client (fixture: http://jellyfin.test:8096),
  // on its video route with a full-page player or in browser fullscreen.
  for (const hash of ['#/video', '#!/video', '#!/videoosd.html', '#/video?serverId=fixture']) {
    await stateCase({url:'http://jellyfin.test:8096/web/'+hash}, true);
  }
  await stateCase({url:'http://jellyfin.test:8096/web/index.html#/video'}, true);
  for (const hash of ['#/home', '#/details?id=fixture', '#/tv', '#/videos']) {
    await stateCase({url:'http://jellyfin.test:8096/web/'+hash}, false); // theme videos, trailers
  }
  await stateCase({url:'http://jellyfin.test:8096/web/#/details?id=fixture', fullscreen:true}, true);
  await stateCase({url:'http://jellyfin.test:8096/web/#/video', bounds:{left:900, top:500, width:320, height:180}}, false);
  await stateCase({url:'http://jellyfin.test:8096/web/#/video', editing:true}, true, false);
  await stateCase({url:'http://jellyfin.test:8096/web/#/video', live:true}, true);
  for (const url of ['http://jellyfin.test:8096/web/#/login', 'http://jellyfin.test:8096/web/#!/login.html',
      'http://jellyfin.test:8096/web/#/wizard/start', 'https://jellyfin.test:8096/web/#/video',
      'http://jellyfin.test:8920/web/#/video', 'http://jellyfin.test.evil.test:8096/web/#/video',
      'http://other.test:8096/web/#/video', 'http://jellyfin.test:8096/System/#/video']) {
    await stateCase({url, fullscreen:true}, false);
  }
  const jelly = fixture({url:'http://jellyfin.test:8096/web/#/video', paused:true});
  assert.equal((await jelly.run(scripts.commands.toggle_play)).ok,true);
  assert.equal(jelly.video.paused,false);
  assert.equal((await jelly.run(scripts.commands.forward_10)).ok,true);
  assert.equal(jelly.video.currentTime,40);
  assert.equal((await jelly.run(scripts.commands.back_10)).ok,true);
  assert.equal(jelly.video.currentTime,30);
  const jellyHome = fixture({url:'http://jellyfin.test:8096/web/#/home'});
  assert.equal((await jellyHome.run(scripts.commands.toggle_play)).reason,'no_video');
  const jellyPrivate = await stateCase({url:'http://jellyfin.test:8096/web/#/video?id=private-fixture'}, true);
  assert(!JSON.stringify(jellyPrivate.state).includes('private'));
  assert(!JSON.stringify(jellyPrivate.state).includes('jellyfin.test'));
  checks+=5;

  // Existing providers retain their route guards independent of new geometry.
  for (const [url, expected] of [['https://www.netflix.com/browse',false],
      ['https://www.netflix.com/watch/example',true], ['https://www.disneyplus.com/play/example',true],
      ['https://www.disneyplus.com/search',false], ['https://play.hbomax.com/video/watch/example',true]]) {
    await stateCase({url, bounds:{left:0,top:0,width:320,height:180}}, expected);
  }
  for (const name of ['toggle_play','back_10','forward_10']) {
    const prime = fixture();
    assert.equal((await prime.run(scripts.commands[name])).shortcut, true);
    assert.equal(prime.video.currentTime,30);
    const editor = fixture({editing:true});
    assert.equal((await editor.run(scripts.commands[name])).reason,'editor_focused');
    const preview = fixture({url:'https://www.primevideo.com/'});
    assert.equal((await preview.run(scripts.commands[name])).reason,'no_video');
    checks+=3;
  }
  const plex = fixture({url:'https://app.plex.tv/desktop/',plexFull:true,paused:true});
  assert.equal((await plex.run(scripts.commands.toggle_play)).ok,true);
  assert.equal(plex.video.paused,false);
  assert.equal((await plex.run(scripts.commands.forward_10)).ok,true);
  assert.equal(plex.video.currentTime,40);
  assert.equal((await plex.run(scripts.commands.back_10)).ok,true);
  assert.equal(plex.video.currentTime,30);
  const live = fixture({url:'https://app.plex.tv/desktop/',plexFull:true,live:true});
  assert.equal((await live.run(scripts.commands.forward_10)).reason,'not_seekable');
  checks+=4;
  for (const [url, expected] of [['https://www.youtube.com/watch?v=fixture',true],
      ['https://m.youtube.com/watch?v=fixture',true], ['https://www.youtube.com/',false],
      ['https://www.youtube.com/results?search_query=fixture',false], ['https://www.youtube.com/shorts/fixture',false],
      ['https://youtube.com.evil.test/watch?v=fixture',false], ['http://www.youtube.com/watch?v=fixture',false]]) {
    await stateCase({url, bounds:{left:24,top:80,width:854,height:480}}, expected);
  }
  await stateCase({url:'https://www.youtube.com/watch?v=fixture', editing:true}, true, false);
  for (const [url, browsing] of [['https://www.youtube.com/watch?v=fixture','https://www.youtube.com/']]) {
    const page = fixture({url, paused:true});
    assert.equal((await page.run(scripts.commands.toggle_play)).ok,true);
    assert.equal(page.video.paused,false);
    assert.equal((await page.run(scripts.commands.forward_10)).ok,true);
    assert.equal(page.video.currentTime,40);
    assert.equal((await page.run(scripts.commands.back_10)).ok,true);
    assert.equal(page.video.currentTime,30);
    const preview = fixture({url:browsing});
    assert.equal((await preview.run(scripts.commands.toggle_play)).reason,'no_video');
    assert.equal(preview.video.paused,false);
    checks+=2;
  }
  const sensitive = await stateCase({url:'https://app.plex.tv/desktop/?token=private-fixture#!/server/private-id',
    plexFull:true},true);
  assert(!JSON.stringify(sensitive.state).includes('private'));
  assert(!JSON.stringify(sensitive.state).includes('plex.tv'));
  checks++;
  console.log(JSON.stringify({passed:checks,provider_access:false,kind:'offline DOM model'}));
})().catch(error=>{console.error(error);process.exitCode=1;});
