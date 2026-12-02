(function () {
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  // 3D tilt for cards that opt in
  if (!reduce) {
    document.querySelectorAll(".tilt, .tilt-soft").forEach(function (el) {
      var max = el.classList.contains("tilt-soft") ? 2.5 : 9;
      el.addEventListener("mousemove", function (e) {
        var r = el.getBoundingClientRect();
        var x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5;
        el.style.transform = "perspective(900px) rotateX(" + (-y * max) + "deg) rotateY(" + (x * max) + "deg)";
      });
      el.addEventListener("mouseleave", function () { el.style.transform = ""; });
    });
  }
  // mobile sidebar
  var side = document.getElementById("side"), btn = document.getElementById("menuBtn");
  if (btn) btn.addEventListener("click", function () { side.classList.toggle("open"); });
  // inline formsets: add a row from the <template>
  document.querySelectorAll(".inl").forEach(function (box) {
    var p = box.dataset.prefix, total = box.querySelector("#id_" + p + "-TOTAL_FORMS");
    var tpl = box.querySelector("template"), body = box.querySelector("tbody");
    box.querySelector(".add-row").addEventListener("click", function () {
      var n = parseInt(total.value, 10);
      body.insertAdjacentHTML("beforeend", tpl.innerHTML.replace(/__prefix__/g, n));
      total.value = n + 1;
    });
  });
  // fade success toasts
  document.querySelectorAll(".toast.success").forEach(function (t) { setTimeout(function () { t.style.display = "none"; }, 4500); });
})();
