(function () {
  var form = document.getElementById("filter-form");
  var input = document.getElementById("q");
  if (form && input) {
    var timer = null;
    input.addEventListener("input", function () {
      clearTimeout(timer);
      timer = setTimeout(function () {
        var params = new URLSearchParams(window.location.search);
        if (input.value.trim()) params.set("q", input.value.trim());
        else params.delete("q");
        var next = "/" + (params.toString() ? "?" + params.toString() : "");
        window.history.replaceState({}, "", next);
        var needle = input.value.trim().toLowerCase();
        document.querySelectorAll(".card[data-search]").forEach(function (card) {
          card.style.display = !needle || card.getAttribute("data-search").indexOf(needle) !== -1 ? "" : "none";
        });
      }, 120);
    });
  }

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
