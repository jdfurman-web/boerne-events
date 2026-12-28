(function () {
  var form = document.getElementById("filter-form");
  var input = document.getElementById("q");
  var town = document.getElementById("town");
  if (form && town) {
    town.addEventListener("change", function () {
      var params = new URLSearchParams(window.location.search);
      params.delete("town");
      if (input && input.value.trim()) params.set("q", input.value.trim());
      else params.delete("q");
      var path = town.value ? "/" + town.value : "/";
      var qs = params.toString();
      window.location = path + (qs ? "?" + qs : "");
    });
  }
  if (form && input) {
    var timer = null;
    input.addEventListener("input", function () {
      clearTimeout(timer);
      timer = setTimeout(function () {
        var params = new URLSearchParams(window.location.search);
        if (input.value.trim()) params.set("q", input.value.trim());
        else params.delete("q");
        var next = window.location.pathname + (params.toString() ? "?" + params.toString() : "");
        window.history.replaceState({}, "", next);
        var needle = input.value.trim().toLowerCase();
        document.querySelectorAll(".card[data-search]").forEach(function (card) {
          card.style.display = !needle || card.getAttribute("data-search").indexOf(needle) !== -1 ? "" : "none";
        });
        document.querySelectorAll(".day").forEach(function (day) {
          var visible = Array.prototype.some.call(day.querySelectorAll(".card[data-search]"), function (card) {
            return card.style.display !== "none";
          });
          day.style.display = visible ? "" : "none";
        });
      }, 120);
    });
  }

  function shareUrl(url, title) {
    if (navigator.share) {
      return navigator.share({ title: title, url: url }).catch(function () {});
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(url);
    }
    window.prompt("Copy this link", url);
    return Promise.resolve();
  }

  document.querySelectorAll(".share-card").forEach(function (btn) {
    btn.addEventListener("click", function () {
      shareUrl(btn.getAttribute("data-url") || window.location.href, btn.getAttribute("data-title") || document.title);
    });
  });

  var shareBtn = document.getElementById("share-btn");
  var fallback = document.getElementById("share-fallback");
  if (shareBtn) {
    shareBtn.addEventListener("click", async function () {
      var url = shareBtn.getAttribute("data-url") || window.location.href;
      var title = shareBtn.getAttribute("data-title") || document.title;
      if (navigator.share) {
        try {
          await navigator.share({ title: title, url: url });
          return;
        } catch (err) {}
      }
      if (fallback) fallback.hidden = false;
    });
  }
  var copyBtn = document.getElementById("copy-link");
  if (copyBtn) {
    copyBtn.addEventListener("click", async function () {
      var url = (shareBtn && shareBtn.getAttribute("data-url")) || window.location.href;
      try {
        await navigator.clipboard.writeText(url);
        copyBtn.textContent = "Copied";
      } catch (err) {
        window.prompt("Copy this link", url);
      }
    });
  }
})();
