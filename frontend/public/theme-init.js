(function () {
  try {
    var pref = localStorage.getItem("aichat_theme") || "system";
    var resolved = pref;
    if (pref === "system") {
      resolved =
        window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches
          ? "dark"
          : "light";
    }
    if (resolved !== "dark" && resolved !== "light") {
      resolved = "light";
    }
    document.documentElement.dataset.theme = resolved;
    document.documentElement.style.colorScheme = resolved;
  } catch (e) {
    // Ignore storage access errors in private contexts
  }
})();
