const { withAndroidManifest } = require("expo/config-plugins");

module.exports = function withAndroidCleartextTraffic(config) {
  return withAndroidManifest(config, (config) => {
    const mainApplication = config.modResults.manifest.application?.[0];
    if (!mainApplication) {
      throw new Error("Android manifest has no application element.");
    }

    mainApplication.$["android:usesCleartextTraffic"] = "true";
    return config;
  });
};
