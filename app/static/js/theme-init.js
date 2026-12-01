/*
 * Runs in <head> before the page renders, so the correct theme is applied
 * immediately (no white flash in dark mode). Kept in its own file because
 * the Content Security Policy blocks inline scripts.
 */
(function () {
  var theme = null;
  try {
    theme = localStorage.getItem("taskflow-theme");
  } catch (e) {
    /* storage unavailable (private mode) — fall back to the OS preference */
  }
  if (theme !== "light" && theme !== "dark") {
    theme = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  document.documentElement.setAttribute("data-theme", theme);

  try {
    if (localStorage.getItem("taskflow-sidebar") === "collapsed") {
      document.documentElement.classList.add("sidebar-collapsed");
    }
  } catch (e) {
    /* ignore */
  }
})();
