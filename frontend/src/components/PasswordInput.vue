<script setup>
import { ref } from 'vue';

defineProps({
  id: { type: String, required: true },
  name: { type: String, required: true },
  label: { type: String, required: true },
  modelValue: { type: String, default: '' },
  error: { type: String, default: '' },
  placeholder: { type: String, default: '' },
  autocomplete: { type: String, default: 'current-password' },
  required: { type: Boolean, default: true },
});

const emit = defineEmits(['update:modelValue', 'clear-error']);
const visible = ref(false);

function onInput(event) {
  emit('update:modelValue', event.target.value);
  emit('clear-error');
}
</script>

<template>
  <div>
    <div class="flex items-center justify-between mb-1.5">
      <label :for="id" class="block text-sm font-medium text-slate-700">{{ label }}</label>
      <button
        type="button"
        @click="visible = !visible"
        class="text-xs font-semibold text-blue-600 hover:text-blue-700 focus:outline-none"
      >
        {{ visible ? 'Hide' : 'Show' }}
      </button>
    </div>

    <input
      :id="id"
      :name="name"
      :type="visible ? 'text' : 'password'"
      :autocomplete="autocomplete"
      :required="required"
      :value="modelValue"
      :placeholder="placeholder"
      @input="onInput"
      :class="
        error
          ? 'border-red-400 focus:border-red-500 focus:ring-red-200'
          : 'border-slate-300 focus:border-blue-500 focus:ring-blue-200'
      "
      class="w-full rounded-xl border bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder-slate-400 shadow-sm transition focus:outline-none focus:ring-4"
    />

    <slot />

    <p v-if="error" class="mt-1.5 text-xs font-medium text-red-600">
      {{ error }}
    </p>
  </div>
</template>
