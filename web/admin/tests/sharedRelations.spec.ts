import { it, expect, vi } from "vitest";
import { defineComponent } from "vue";
import { flushPromises, shallowMount } from "@vue/test-utils";
import SharedRelations from "../src/components/medical/SharedRelations.vue";
import http from "../src/api/http";
vi.mock("../src/api/http", () => ({ default: { get: vi.fn() } }));
const pager = defineComponent({
  name: "Pager",
  template: `<button @click="$emit('change',2)">next</button>`,
});
const table = defineComponent({
  name: "Grid",
  props: ["dataSource"],
  template: "<div>{{dataSource[0]?.username}}</div>",
});
it("requests a specific page and discards results belonging to the previous member", async () => {
  const get = vi.mocked(http.get);
  let complete!: (v: unknown) => void;
  get
    .mockResolvedValueOnce({
      items: [{ username: "first" }],
      pagination: { page: 1, total: 25 },
    })
    .mockImplementationOnce(
      () =>
        new Promise((r) => {
          complete = r;
        }),
    )
    .mockResolvedValueOnce({
      items: [{ username: "replacement" }],
      pagination: { page: 1, total: 1 },
    });
  const wrapper = shallowMount(SharedRelations, {
    props: { userId: 1, memberId: 2, history: true },
    global: {
      stubs: {
        "a-pagination": pager,
        "a-table": table,
        "a-table-column": true,
        "a-alert": true,
        "a-button": true,
      },
    },
  });
  await flushPromises();
  expect(wrapper.text()).toContain("first");
  await wrapper.get("button").trigger("click");
  expect(get).toHaveBeenLastCalledWith(
    "/api/admin/v1/medical-data/users/1/members/2/shared-relations/",
    { params: { include_history: "true", page: 2, page_size: 20 } },
  );
  await wrapper.setProps({ memberId: 3 });
  await flushPromises();
  complete({
    items: [{ username: "old" }],
    pagination: { page: 2, total: 25 },
  });
  await flushPromises();
  expect(wrapper.text()).toBe("replacement");
  wrapper.unmount();
});
