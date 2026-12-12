const query = new URLSearchParams(location.search);
const fragment = new URLSearchParams(location.hash.slice(1));

if (query.has("next") || fragment.has("verify-email")) {
  location.replace("/pages/login.html" + location.search + location.hash);
} else if (["#about", "#blog", "#contact"].includes(location.hash)) {
  location.replace("/pages/landing.html" + location.search + location.hash);
}
