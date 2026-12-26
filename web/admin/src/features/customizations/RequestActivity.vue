<script setup lang="ts">
import { computed } from "vue";
import dayjs from "dayjs";
import type { Detail } from "./types";
import { eventLabels, notificationText } from "./domain";
const props = defineProps<{ d: Detail; busy: boolean; allowed: boolean }>();
const emit = defineEmits<{ remind: [] }>();
function formatDate(raw?: string | null) {
  return raw ? dayjs(raw).format("YYYY-MM-DD HH:mm") : "未设置";
}
const reminderCooling = computed(
  () =>
    !!props.d?.reminder_available_at &&
    dayjs(props.d.reminder_available_at).isAfter(dayjs()),
);
function noticeTitle(scene: string) {
  return eventLabels[scene.split(".").at(-1) ?? ""] ?? "定制进度提醒";
}
</script>
<template>
  <a-card title="通知投递"
    ><a-space
      ><a-button
        :disabled="!allowed || reminderCooling || busy"
        :loading="busy"
        @click="emit('remind')"
        >发送待办提醒</a-button
      ><router-link to="/notifications/apns"
        >完整 APNs 投递记录</router-link
      ></a-space
    >
    <p class="secondary spaced">
      {{
        reminderCooling
          ? "下次可提醒时间：" + formatDate(d.reminder_available_at)
          : "每小时最多一次；只对待补充或待查看成品发送提醒。"
      }}
    </p>
    <p class="secondary">
      APNs 已受理不表示用户已看到，推送失败不影响领取成品。
    </p>
    <a-list :data-source="d.notifications"
      ><template #renderItem="{ item }"
        ><a-list-item
          ><div>
            <strong>{{ noticeTitle(item.scene) }}</strong>
            <p>{{ notificationText(item) }}</p>
            <small class="secondary"
              >{{ formatDate(item.created_at) }} · 通知记录 {{ item.id
              }}<template v-if="item.deliveries.length">
                · 已尝试
                {{ item.deliveries.at(-1)?.attempt_count }}
                次</template
              ></small
            >
            <div v-if="item.deliveries.at(-1)?.message_id">
              <router-link
                :to="{
                  path: '/notifications/apns',
                  query: {
                    message_id: item.deliveries.at(-1)?.message_id,
                  },
                }"
                >查看这条通知的完整投递记录</router-link
              >
            </div>
          </div></a-list-item
        ></template
      ><template #empty
        ><a-empty description="暂无通知记录" /></template></a-list
  ></a-card>
  <a-row :gutter="24" class="spaced"
    ><a-col :xs="24" :lg="12"
      ><h3>用户可见动态</h3>
      <a-timeline
        ><a-timeline-item
          v-for="event in [...d.events].reverse()"
          :key="event.id"
          ><strong>{{ eventLabels[event.action] || "定制状态更新" }}</strong>
          <p class="preserve">{{ event.message }}</p>
          <small class="secondary">{{
            formatDate(event.created_at)
          }}</small></a-timeline-item
        ></a-timeline
      ></a-col
    ><a-col :xs="24" :lg="12"
      ><h3>管理员操作记录</h3>
      <a-timeline
        ><a-timeline-item v-for="event in d.audit" :key="event.id"
          ><strong
            >{{ event.actor }} ·
            {{ eventLabels[event.action] || event.action }}</strong
          >
          <p class="preserve">{{ event.details.message }}</p>
          <small class="secondary"
            >{{ formatDate(event.created_at) }} · 修订
            {{ event.details.revision }}</small
          ></a-timeline-item
        ></a-timeline
      ></a-col
    ></a-row
  >
</template>
<style scoped>
.secondary {
  color: #667085;
}
.spaced {
  margin-top: 16px;
}
.preserve {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
</style>
