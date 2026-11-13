"use strict";

(() => {
  function createPointLight(cool, flared, bloomEnabled = true) {
    const sprite = document.createElement("canvas");
    sprite.width = sprite.height = 128;
    const brush = sprite.getContext("2d");
    const tint = cool ? "185,205,225" : "213,222,230";
    if (bloomEnabled) {
      const bloom = brush.createRadialGradient(64, 64, 0, 64, 64, 62);
      bloom.addColorStop(0, `rgba(${tint},.6)`);
      bloom.addColorStop(.12, `rgba(${tint},.3)`);
      bloom.addColorStop(.3, `rgba(${tint},.075)`);
      bloom.addColorStop(.65, `rgba(${tint},.014)`);
      bloom.addColorStop(1, `rgba(${tint},0)`);
      brush.fillStyle = bloom;
      brush.fillRect(0, 0, 128, 128);
    }

    if (flared) {
      brush.save();
      brush.translate(64, 64);
      brush.rotate(-.32);
      for (let axis = 0; axis < 2; axis++) {
        const ray = brush.createLinearGradient(-46, 0, 46, 0);
        ray.addColorStop(0, `rgba(${tint},0)`);
        ray.addColorStop(.5, `rgba(${tint},.28)`);
        ray.addColorStop(1, `rgba(${tint},0)`);
        brush.fillStyle = ray;
        brush.beginPath();
        brush.moveTo(-46, 0); brush.lineTo(0, -1.1);
        brush.lineTo(46, 0); brush.lineTo(0, 1.1);
        brush.closePath(); brush.fill();
        brush.rotate(Math.PI / 2);
      }
      brush.restore();
    }

    const core = brush.createRadialGradient(62.6, 62.2, .4, 64, 64, 9);
    core.addColorStop(0, "rgba(238,247,252,1)");
    core.addColorStop(.3, "rgba(238,247,252,1)");
    core.addColorStop(.56, cool ? "rgba(220,234,245,.98)" : "rgba(228,235,241,.98)");
    core.addColorStop(.8, `rgba(${tint},.6)`);
    core.addColorStop(1, `rgba(${tint},0)`);
    brush.fillStyle = core;
    brush.fillRect(54, 54, 20, 20);
    return sprite;
  }

  window.SecureDroidLights = Object.freeze({createPointLight});
})();

