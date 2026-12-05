const scene = document.getElementById("intro");
const stage = scene.querySelector(".intro-stage");
const hint = scene.querySelector(".scroll-link");
const introButton = scene.querySelector(".intro-brand");
const ripple = scene.querySelector(".intro-ripple");
const hero = scene.querySelector(".cover");
const heroLink = scene.querySelector(".hero-link");
const canvas = scene.querySelector(".wave-art");
const context = canvas.getContext("2d");
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");

let scrollFrame = 0;
let waveFrame = 0;
let width = 0;
let height = 0;
let progress = 0;
let isVisible = false;
let lastDraw = 0;
let revealRequested = false;

const clamp = (value) => Math.max(0, Math.min(1, value));

function ease(start, end, value) {
  const x = clamp((value - start) / (end - start));
  return x * x * (3 - 2 * x);
}

function updateIntro() {
  scrollFrame = 0;
  if (reduceMotion.matches || scene.offsetHeight === 0) {
    document.body.classList.remove("wave-intro-active");
    return;
  }
  const travel = scene.offsetHeight - stage.offsetHeight;
  progress = travel > 0 ? clamp(-scene.getBoundingClientRect().top / travel) : 1;
  scene.style.setProperty("--reveal", ease(.08, .9, progress).toFixed(4));
  scene.style.setProperty("--intro-alpha", (1 - ease(.18, .56, progress)).toFixed(4));
  scene.style.setProperty("--logo-scale", (1 + ease(.07, .55, progress) * .36).toFixed(4));
  scene.style.setProperty("--lift-progress", ease(.6, 1, progress).toFixed(4));
  scene.style.setProperty("--copy-alpha", ease(.5, .91, progress).toFixed(4));
  document.body.style.setProperty("--header-alpha", ease(.44, .77, progress).toFixed(4));
  document.body.classList.toggle("wave-intro-active", progress < .77);
  introButton.hidden = progress >= .56;
  hint.hidden = progress >= .22 && document.activeElement !== hint;
  hero.inert = progress < .69;
  if (revealRequested && progress >= .9) {
    heroLink.focus({preventScroll: true});
    revealRequested = false;
  }
  requestWave();
}

function requestIntro() {
  if (!scrollFrame) scrollFrame = requestAnimationFrame(updateIntro);
}

function waveProfile(x, depth, time) {
  const swell = x * 5.6 - time * .61 + depth * 1.19;
  const crosswave = x * 13.2 + time * .42 - depth * 1.7;
  const rightSide = .48 + .52 * x;
  const roll = Math.sin(swell) * (.8 + .2 * Math.cos(time * .31 + depth));
  const ripples = Math.sin(crosswave) * .25 + Math.sin(x * 23 + time * .68 - depth * 2) * .075;
  return height * (.66 + depth * .093 + rightSide * (.19 * roll + .103 * ripples));
}

function surfacePath(depth, time, close = false) {
  context.beginPath();
  const segments = 78;
  for (let index = 0; index <= segments; index++) {
    const x = index / segments;
    const y = waveProfile(x, depth, time);
    if (index === 0) context.moveTo(0, y);
    else context.lineTo(x * width, y);
  }
  if (close) {
    context.lineTo(width, height + 1);
    context.lineTo(0, height + 1);
    context.closePath();
  }
}

function paintWave(time) {
  if (!context || !width || !height) return;
  context.clearRect(0, 0, width, height);

  const haloX = width * (.79 + Math.sin(time * .34) * .08);
  const halo = context.createRadialGradient(haloX, height * .78, 0, haloX, height * .78, width * .49);
  halo.addColorStop(0, "#287dce6c");
  halo.addColorStop(.51, "#1c66bc37");
  halo.addColorStop(1, "#0b245100");
  context.fillStyle = halo;
  context.fillRect(0, 0, width, height);

  const line = context.createLinearGradient(0, 0, width, 0);
  line.addColorStop(0, "#205fb600");
  line.addColorStop(.38, "#3d9ae48c");
  line.addColorStop(.75, "#a4eaff");
  line.addColorStop(1, "#61b6fd88");

  for (let depth = -2; depth < 2; depth += .25) {
    surfacePath(depth, time);
    context.strokeStyle = line;
    context.globalAlpha = .09 + (depth + 2) * .035;
    context.lineWidth = .82;
    context.stroke();
  }
  context.globalAlpha = 1;

  const depths = [-.67, .28, 1.16, 1.92];
  const colors = [
    ["#449fee", "#1a66b0bb", "#0b31669c"],
    ["#7fd8ff", "#208ee3dc", "#0a367cc7"],
    ["#3399ee", "#1964b3e8", "#0a2b61"],
    ["#2364aa", "#114c93fb", "#081c49"],
  ];
  for (let index = 0; index < depths.length; index++) {
    const depth = depths[index];
    const [rim, body, shadow] = colors[index];
    const fill = context.createLinearGradient(width * .86, height * (.47 + depth * .07), width * .59, height * (.93 + depth * .07));
    fill.addColorStop(0, rim);
    fill.addColorStop(.43, body);
    fill.addColorStop(1, shadow);
    surfacePath(depth, time, true);
    context.fillStyle = fill;
    context.fill();

    surfacePath(depth, time);
    context.strokeStyle = line;
    context.globalAlpha = index === 1 ? .9 : .32;
    context.lineWidth = index === 1 ? 1.65 : 1;
    context.stroke();
    context.globalAlpha = 1;
  }

  for (let index = 0; index < 19; index++) {
    const depth = 1.93 + index * .054;
    surfacePath(depth, time + index * .044);
    context.strokeStyle = line;
    context.globalAlpha = (1 - index / 20) * .22;
    context.lineWidth = .85;
    context.stroke();
  }
  context.globalAlpha = 1;
}

function requestWave() {
  if (context && !waveFrame && !reduceMotion.matches && isVisible && !document.hidden && progress > .08) {
    waveFrame = requestAnimationFrame(animateWave);
  }
}

function animateWave(timestamp) {
  waveFrame = 0;
  if (timestamp - lastDraw >= 32) {
    paintWave(timestamp / 1000 + progress * 2.8);
    lastDraw = timestamp;
  }
  requestWave();
}

function resizeWave() {
  if (!context) return;
  width = canvas.clientWidth;
  height = canvas.clientHeight;
  if (!width || !height) return;
  const ratio = Math.min(devicePixelRatio || 1, 1.65);
  canvas.width = Math.ceil(width * ratio);
  canvas.height = Math.ceil(height * ratio);
  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  paintWave(.9);
  requestWave();
}

function syncWavePreference() {
  scene.classList.toggle("has-motion", !reduceMotion.matches);
  hint.hidden = true;
  hero.inert = false;
  if (reduceMotion.matches && waveFrame) {
    cancelAnimationFrame(waveFrame);
    waveFrame = 0;
  }
  resizeWave();
  updateIntro();
}

function openHero(event) {
  event.preventDefault();
  const target = scrollY + scene.getBoundingClientRect().top + scene.offsetHeight - stage.offsetHeight;
  ripple.classList.add("is-active");
  revealRequested = true;
  scrollTo({top: target, behavior: "smooth"});
}
hint.addEventListener("click", openHero);
introButton.addEventListener("click", openHero);
ripple.addEventListener("animationend", () => ripple.classList.remove("is-active"));
reduceMotion.addEventListener("change", syncWavePreference);
addEventListener("scroll", requestIntro, {passive: true});
addEventListener("resize", requestIntro);
addEventListener("wave:view-ready", requestIntro);
document.addEventListener("visibilitychange", requestWave);
if (context) {
  new ResizeObserver(resizeWave).observe(hero);
  new IntersectionObserver(([entry]) => {
    isVisible = entry.isIntersecting;
    requestWave();
  }).observe(hero);
}
syncWavePreference();
