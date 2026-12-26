import { createApp } from "vue";
import "ant-design-vue/dist/reset.css";
import { createPinia } from "pinia";

import { syncSession } from "./api/session";
import App from "./App.vue";
import router from "./router";
import "./style.css";

const app = createApp(App);
app.use(createPinia());
app.use(router);
app.mount("#app");

window.addEventListener("storage", (event) => {
  if (
    event.storageArea !== localStorage ||
    (event.key && !["admin_access_token", "admin_login_id"].includes(event.key))
  )
    return;
  if (!syncSession()) window.location.replace("/login");
});
