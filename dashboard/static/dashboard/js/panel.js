(function () {
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  // stagger index for entrance animations (siblings appear one after another)
  document.querySelectorAll(".tiles .tile, .cols > *, .content > .panel, .tbl tbody tr, .grid .fld, .chips .chip").forEach(function (el) {
    el.style.setProperty("--i", Math.min(Array.prototype.indexOf.call(el.parentNode.children, el), 14));
  });
  // cursor spotlight on panels and tiles (CSS reads --mx / --my)
  document.querySelectorAll(".panel, .tile").forEach(function (el) {
    el.addEventListener("pointermove", function (e) {
      var r = el.getBoundingClientRect();
      el.style.setProperty("--mx", (e.clientX - r.left) + "px");
      el.style.setProperty("--my", (e.clientY - r.top) + "px");
    });
  });
  // 3D tilt for cards that opt in: eased on the way in, springs back softly on the way out
  if (!reduce) {
    document.querySelectorAll(".tilt, .tilt-soft").forEach(function (el) {
      var max = el.classList.contains("tilt-soft") ? 2.5 : 9, raf = 0;
      el.addEventListener("mousemove", function (e) {
        if (raf) return;
        raf = requestAnimationFrame(function () {
          raf = 0;
          var r = el.getBoundingClientRect();
          var x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5;
          el.style.transition = "transform .12s ease-out, box-shadow .35s, translate .35s, border-color .35s";
          el.style.transform = "perspective(900px) rotateX(" + (-y * max) + "deg) rotateY(" + (x * max) + "deg)";
        });
      });
      el.addEventListener("mouseleave", function () {
        el.style.transition = "transform .7s cubic-bezier(.2,.8,.2,1), box-shadow .35s, translate .35s, border-color .35s";
        el.style.transform = "";
      });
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
  // product form: ticking sizes / colours fills the stock-combination rows at once (no save or reload needed)
  (function () {
    var sizesSel = document.getElementById("id_sizes"), colorsSel = document.getElementById("id_colors");
    if (!sizesSel || !colorsSel) return;
    var box = null;
    document.querySelectorAll(".inl").forEach(function (b) {
      var t = b.querySelector("template");
      if (t && /-size"/.test(t.innerHTML) && /-color"/.test(t.innerHTML) && /-stock"/.test(t.innerHTML)) box = b;
    });
    if (!box) return;
    var body = box.querySelector("tbody"), addBtn = box.querySelector(".add-row");
    var hint = document.createElement("p");
    hint.className = "muted";
    hint.textContent = "ترکیب‌ها خودکار از روی سایزها و رنگ‌های انتخاب‌شده ساخته می‌شوند؛ فقط تعداد (موجودی) هر ترکیب را وارد کنید و ذخیره بزنید.";
    box.querySelector("h2").insertAdjacentElement("afterend", hint);

    function selected(sel) { return Array.prototype.map.call(sel.selectedOptions, function (o) { return o.value; }); }
    function parts(tr) {
      return {
        size: tr.querySelector('select[name$="-size"]'), color: tr.querySelector('select[name$="-color"]'),
        stock: tr.querySelector('input[name$="-stock"]'), del: tr.querySelector('input[name$="-DELETE"]'),
        id: tr.querySelector('input[name$="-id"]')
      };
    }
    function rows() {
      return Array.prototype.filter.call(body.querySelectorAll("tr"), function (tr) { return parts(tr).size && parts(tr).color; });
    }
    function drop(tr, isNew) {
      var d = parts(tr).del;
      tr.classList.add("will-delete");
      if (d) d.checked = true;
      if (isNew) { if (d) tr.style.display = "none"; else tr.remove(); }
    }
    function restore(tr) {
      var d = parts(tr).del;
      tr.classList.remove("will-delete");
      tr.style.display = "";
      if (d) d.checked = false;
    }

    function sync() {
      var sizes = selected(sizesSel), colors = selected(colorsSel);
      if (!sizes.length && !colors.length) return;
      var wanted = {}, order = [];
      (sizes.length ? sizes : [""]).forEach(function (s) {
        (colors.length ? colors : [""]).forEach(function (c) { wanted[s + "|" + c] = [s, c]; order.push(s + "|" + c); });
      });
      var have = {};
      rows().forEach(function (tr) {
        var r = parts(tr), key = r.size.value + "|" + r.color.value, isNew = !(r.id && r.id.value);
        if (wanted[key]) {
          have[key] = true;
          if (tr.classList.contains("will-delete")) restore(tr);
        } else if (!tr.classList.contains("will-delete")) {
          if (isNew && tr.classList.contains("new-combo")) drop(tr, true);
          else if (!isNew && (parseInt(r.stock.value, 10) || 0) === 0) drop(tr, false);   // rows that hold stock are kept
        }
      });
      order.forEach(function (key) {
        if (have[key]) return;
        addBtn.click();
        var tr = body.lastElementChild, r = parts(tr);
        r.size.value = wanted[key][0];
        r.color.value = wanted[key][1];
        tr.classList.add("new-combo");
      });
    }
    sizesSel.addEventListener("change", sync);
    colorsSel.addEventListener("change", sync);
  })();
  // fade success toasts
  document.querySelectorAll(".toast.success").forEach(function (t) { setTimeout(function () { t.style.display = "none"; }, 4500); });
})();