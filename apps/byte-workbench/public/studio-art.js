// Original low-resolution scenery. Roles, names and evidence live in the DOM.
const palettes = [
  ["#222953", "#394677", "#6277ac", "#9bb8e1", "#48e9d1", "#aefcda", "#264c65"],
  ["#37274f", "#574171", "#8365a1", "#c795c9", "#fe9774", "#ffdc9e", "#914c60"],
  ["#122e46", "#235065", "#417589", "#80bbbc", "#77ceff", "#d3f3ff", "#335488"],
  ["#332346", "#493764", "#76548c", "#b092cc", "#bfa1ff", "#ffb5ef", "#664a99"],
  ["#302939", "#554053", "#76566b", "#cc9290", "#ffbf62", "#fff2a7", "#a25250"],
];
function pen(canvas, w, h) {
  canvas.width = w;
  canvas.height = h;
  const g = canvas.getContext("2d");
  g.imageSmoothingEnabled = false;
  return (x, y, a, b, c) => {
    g.fillStyle = c;
    g.fillRect(x, y, a, b);
  };
}
const ink = "#101328",
  snow = "#fff2d0";
function city(r, x, y, w, h, n) {
  const sky = [
    ["#2c325d", "#605296", "#dd79a0", "#ffbf89"],
    ["#383261", "#7654a1", "#fa987e", "#ffda96"],
    ["#19294d", "#345582", "#549db1", "#ffcfac"],
  ][n % 3];
  r(x, y, w, h, sky[0]);
  for (let j = 1; j < 4; j++)
    r(x, y + Math.floor((j * h) / 5), w, h - Math.floor((j * h) / 5), sky[j]);
  for (let i = 0; i < w; i += 4) {
    r(
      x + i,
      y + ((i * 23 + n * 5) % Math.floor(h * 0.6)),
      1,
      1,
      i % 12 ? snow : "#ffffff82",
    );
    if (i % 28 === 0)
      r(
        x + i,
        y + Math.floor(0.56 * h) + (i % 5),
        Math.min(w - i, 12),
        1,
        "#ffcbbc72",
      );
  }
  for (let j = 0; j < 2; j++)
    for (let i = 0; i < w; i += j ? 9 : 6) {
      const high =
          Math.floor(h * (0.18 + (0.3 * ((i * 5 + n * 2) % 13)) / 13)) -
          (j ? 3 : 0),
        a = Math.min(w - i, j ? 8 : 6);
      r(x + i, y + h - high, a, high, j ? "#212644" : "#594570");
      if (i % 4 === 0 && a >= 4) {
        r(x + i + 2, y + h - high - 4, 1, 4, ink);
        r(x + i + 2, y + h - high - 5, 1, 1, "#ff9294");
      }
      for (let k = 2; k < high; k += 3)
        for (let u = 1; u < a - 1; u += 3)
          r(
            x + i + u,
            y + h - high + k,
            1,
            1,
            (u + i + k) % 4 ? "#f2bb85" : "#77acde",
          );
    }
}
function plant(r, x, y) {
  r(x - 7, y - 1, 14, 2, ink);
  r(x - 4, y - 7, 8, 7, "#995570");
  r(x - 5, y - 8, 10, 3, "#ed9671");
  r(x - 4, y - 8, 6, 1, snow);
  for (let i = -1; i < 2; i++) {
    for (let j = 0; j < 6; j++) {
      r(x + i * j - 1, y - 9 - j * 2, 3, 2, "#217371");
      r(x + i * j - 1, y - 10 - j * 2, 2, 2, i > 0 ? "#6ee2a1" : "#32b292");
    }
    r(x + i * 5 - 2, y - 19 - (i ? 0 : 3), 4, 4, "#4dcc91");
    r(x + i * 5 - 2, y - 19 - (i ? 0 : 3), 3, 1, "#c1f7ac");
  }
}
function books(r, x, y, n) {
  for (let i = 0, dx = 0; i < 6; i++) {
    let h = 6 + ((i * 17 + n) % 5),
      w = 2 + ((i + n) % 3);
    r(
      x + dx,
      y - h,
      w,
      h,
      ["#ffc372", "#c46b7e", "#71bcbd", "#ba97d7", "#8f83ab", "#f3d6a1"][
        (i + n) % 6
      ],
    );
    r(x + dx, y - h + 1, w, 1, "#ffffff55");
    r(x + dx, y - 2, w, 1, "#241c404d");
    dx += w + 1;
  }
}
function person(r, x, y, n, lit, deep) {
  const hair = ["#773d49", "#39345f", "#503453", "#804c44", "#3a2a54"][n % 5],
    hair2 = ["#ef8f58", "#8879ad", "#c583a2", "#e1a069", "#685484"][n % 5];
  const skin = n % 3 === 1 ? "#edac7c" : "#ffd5a2";
  const dot = (a, b, w, h, c) => r(x + a, y + b, w, h, c);
  dot(-11, 3, 22, 18, ink);
  dot(-10, 4, 20, 16, "#49516e");
  dot(-7, 15, 14, 6, deep);
  dot(-9, -9, 18, 13, ink);
  dot(-7, -12, 14, 18, ink);
  dot(-5, -13, 9, 2, ink);
  if (n % 3 === 1) {
    dot(-10, -14, 6, 6, hair);
    dot(-9, -14, 4, 2, hair2);
  }
  dot(-8, -8, 16, 11, hair);
  dot(-6, -11, 12, 4, hair);
  dot(-4, -11, 8, 2, hair2);
  dot(-7, -9, 4, 3, hair2);
  dot(-5, -5, 12, 9, skin);
  dot(-3, 3, 8, 2, skin);
  dot(-6, -5, 5, 3, hair);
  dot(-2, -6, 5, 2, hair);
  dot(-3, -1, 2, 3, ink);
  dot(4, -1, 2, 3, ink);
  dot(-5, 2, 3, 1, "#ef8a78");
  dot(5, 2, 2, 1, "#ed8070");
  if (n % 2 === 0) {
    dot(-9, -4, 3, 7, deep);
    dot(-9, -4, 2, 5, lit);
    dot(7, -5, 2, 6, lit);
    dot(-7, -11, 2, 6, lit);
    dot(-5, -12, 10, 1, lit);
  } else {
    dot(-5, -2, 12, 1, ink);
    dot(-5, -1, 1, 4, ink);
    dot(1, -1, 1, 3, ink);
    dot(-4, 2, 5, 1, ink);
  }
  dot(-7, 6, 15, 9, lit);
  dot(-1, 6, 4, 3, snow);
  dot(-8, 9, 3, 7, deep);
  dot(7, 9, 2, 7, deep);
}
export function drawStudioRoom(canvas, n) {
  const r = pen(canvas, 160, 96),
    [wall, mid, plank, trim, lit, light, deep] = palettes[n % 5];
  r(0, 0, 160, 96, ink);
  r(2, 2, 156, 57, wall);
  r(2, 2, 156, 4, mid);
  r(2, 53, 156, 2, trim);
  for (let x = 4; x < 159; x += 12) r(x, 8, 1, 45, mid);
  for (let y = 56; y < 94; y += 5) {
    r(2, y, 156, 4, mid);
    r(2, y, 156, 1, plank);
    for (let i = 0; i < 150; i += 28) {
      r(i + 3 + (y % 18), y, 1, 4, wall);
      r(i + 6, y + 2, 11, 1, "#ffffff0a");
    }
  }
  r(38, 67, 87, 22, deep);
  r(40, 69, 83, 18, trim);
  r(41, 70, 81, 16, deep);
  for (let i = 43; i < 122; i += 5) {
    r(i, 72, 2, 1, trim);
    r(i, 83, 2, 1, trim);
  }
  r(46, 11, 65, 39, ink);
  city(r, 48, 13, 61, 34, n);
  r(47, 47, 65, 2, trim);
  for (let x = 67; x < 105; x += 21) r(x, 12, 2, 35, wall);
  r(47, 25, 62, 1, wall);
  r(9, 19, 29, 43, ink);
  r(11, 21, 25, 39, wall);
  for (let k = 0; k < 3; k++) {
    let y = 33 + k * 13;
    r(10, y, 27, 2, plank);
    r(10, y, 27, 1, trim);
    if (k === 1 && n % 2) {
      r(13, y - 10, 16, 10, deep);
      r(18, y - 8, 6, 2, light);
    } else books(r, 12, y, n + k);
  }
  if (n === 2) {
    // Framed ocean print and a short cabinet.
    r(7, 16, 31, 29, ink);
    r(9, 18, 27, 25, "#427992");
    r(23, 22, 7, 7, "#ffe09d");
    r(25, 21, 3, 9, "#ffe09d");
    r(9, 31, 27, 12, "#274368");
    for (let i = 0; i < 5; i++) {
      r(13 + i * 3, 31 + i * 2, 10 - i, 1, trim);
      r(11 + i, 33 + i, 2, 1, lit);
    }
    r(10, 42, 26, 3, mid);
    r(12, 39, 3, 4, mid);
    r(17, 37, 3, 7, mid);
    r(8, 46, 31, 14, ink);
    r(10, 48, 27, 10, plank);
    r(13, 50, 21, 6, wall);
    r(27, 52, 3, 2, lit);
  }
  r(117, 20, 28, 20, ink);
  r(119, 22, 24, 16, mid);
  for (let x = 0; x < 3; x++) {
    r(121 + 7 * x, 24 + (x % 2), 5, 7 + (x % 3), x === 1 ? light : trim);
    r(122 + 7 * x, 26 + (x % 2), 3, 1, deep);
  }
  if (n === 1) {
    r(118, 21, 26, 18, "#2c2344");
    for (let i = 0; i < 7; i++) r(120 + i * 3, 32 - i, 4, 2, lit);
    r(134, 25, 6, 2, light);
    r(138, 26, 2, 5, light);
  }
  if (n === 3) {
    r(118, 21, 26, 18, "#271e42");
    r(122, 23, 10, 12, light);
    r(130, 25, 10, 12, "#fff3d6");
    for (let i = 0; i < 3; i++) {
      r(124, 26 + i * 2, 5, 1, mid);
      r(132, 28 + i * 2, 6 - i, 1, plank);
    }
    r(127, 22, 2, 2, lit);
    r(134, 24, 2, 2, lit);
  }
  r(143, 0, 1, 12, ink);
  r(140, 10, 7, 2, ink);
  r(138, 12, 11, 3, deep);
  r(137, 15, 13, 2, lit);
  r(140, 17, 7, 2, light);
  for (let j = 0; j < 8; j++) r(139 - j, 19 + j * 3, 9 + j * 2, 3, "#fff0aa11");
  r(124, 46, 22, 20, ink);
  r(125, 48, 20, 16, plank);
  for (let i = 0; i < 2; i++) {
    r(126, 49 + 7 * i, 18, 6, mid);
    r(133, 50 + 7 * i, 5, 1, trim);
  }
  plant(r, 143, 79);
  plant(r, 17, 78);
  r(21, 80, 12, 3, ink);
  person(r, 68, 48, n, lit, deep);
  r(38, 78, 83, 3, ink);
  r(43, 62, 6, 17, ink);
  r(108, 62, 6, 17, ink);
  r(44, 66, 3, 12, plank);
  r(109, 66, 3, 12, plank);
  r(36, 59, 85, 8, ink);
  r(37, 60, 83, 4, "#e6a576");
  r(37, 63, 83, 2, "#995960");
  r(37, 59, 83, 1, "#ffe2a1");
  r(60, 60, 21, 3, wall);
  r(62, 60, 16, 1, trim);
  r(60, 59, 6, 2, "#ffd3a3");
  r(74, 59, 6, 2, "#ffd3a3");
  r(92, 53, 3, 8, ink);
  r(86, 60, 15, 2, ink);
  r(78, 36, 33, 22, ink);
  r(80, 38, 29, 17, deep);
  r(81, 39, 27, 15, "#182139");
  if (n % 2) {
    for (let k = 0; k < 6; k++) {
      let h = ((k * 5 + 6) % 12) + 1;
      r(83 + k * 4, 53 - h, 3, h, k % 2 ? lit : trim);
    }
  } else {
    for (let k = 0; k < 5; k++) {
      r(
        83 + (k % 2) * 3,
        41 + k * 2,
        6 + ((k * 7) % 14),
        1,
        k % 2 ? light : lit,
      );
    }
    r(102, 51, 4, 1, light);
  }
  r(47, 54, 7, 6, snow);
  r(53, 55, 3, 3, light);
  r(48, 54, 5, 1, deep);
  r(49, 49, 1, 3, "#ffffff80");
  if (n % 2) books(r, 123, 46, n);
  else {
    r(126, 43, 11, 3, lit);
    r(124, 41, 14, 2, trim);
  }
  // A sleeping cat on alternate floors.
  if (n % 2 === 0) {
    r(120, 84, 17, 3, ink);
    r(122, 80, 13, 5, "#ed9965");
    r(120, 78, 7, 6, light);
    r(120, 76, 2, 3, light);
    r(125, 76, 2, 3, light);
    r(121, 81, 2, 1, ink);
    r(124, 81, 2, 1, ink);
  }
}
export function drawSkyline(canvas) {
  const r = pen(canvas, 320, 41);
  city(r, 0, 0, 320, 41, 0);
  r(0, 37, 320, 4, ink);
  r(0, 35, 320, 2, "#786f9c");
  for (let j = 0; j < 3; j++)
    r(228 + j * 2, 10 - j * 2, 12 - j * 4, 5 + j * 4, snow);
  r(232, 6, 7, 3, snow);
  r(264, 34, 40, 2, ink);
  r(272, 27, 18, 8, "#654975");
  r(274, 24, 14, 4, "#8c6491");
  r(278, 5, 2, 23, ink);
  r(278, 4, 2, 2, "#ffb48a");
  r(279, 9, 8, 1, ink);
  r(286, 7, 1, 6, ink);
  for (let j = 0; j < 3; j++) r(266 + j * 5, 9 + j * 5, 4, 5, "#edcce0");
}
