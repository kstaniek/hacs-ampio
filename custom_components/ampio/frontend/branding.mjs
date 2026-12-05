/** Register only Ampio's icon namespace using HA's custom-icon interface. */
let logo;
async function getLogo() {
  if (!logo) {
    logo = fetch("/ampio-panel-brand/icon.svg")
      .then(async (response) => {
        if (!response.ok) throw new Error("Could not load the Ampio icon");
        const svg = new DOMParser().parseFromString(
          await response.text(),
          "image/svg+xml",
        );
        const paths = [...svg.querySelectorAll("path")]
          .map((path) => path.getAttribute("d"))
          .filter(Boolean);
        if (!paths.length || svg.querySelector("parsererror"))
          throw new Error("Invalid Ampio icon");
        return {
          path: paths.join(" "),
          viewBox: svg.documentElement.getAttribute("viewBox"),
        };
      })
      .catch((error) => {
        logo = undefined;
        throw error;
      });
  }
  return logo;
}

window.customIcons ||= {};
window.customIcons["ampio-panel"] ||= {
  getIcon: (name) =>
    name === "logo"
      ? getLogo()
      : Promise.resolve({ path: "", viewBox: "0 0 24 24" }),
};
