import { createApp, defineComponent, h, onErrorCaptured, ref } from "vue";
import App from "./App.vue";
import RouteError from "./components/RouteError.vue";
import router from "./router";
import "./style.css";

const Root = defineComponent({
  name: "Root",
  setup() {
    const boundaryError = ref<Error | null>(null);
    onErrorCaptured((err) => {
      boundaryError.value = err instanceof Error ? err : new Error(String(err));
      return false;
    });
    return () =>
      boundaryError.value
        ? h(RouteError, {
            error: boundaryError.value,
            reset: () => {
              boundaryError.value = null;
            },
          })
        : h(App);
  },
});

createApp(Root).use(router).mount("#app");
