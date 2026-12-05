<script setup>
import { reactive, ref } from 'vue';
import PasswordInput from '../components/PasswordInput.vue';
import { normalizeServerErrors } from '../utils/authHelpers';

const props = defineProps({
  csrfToken: { type: String, required: true },
  actionUrl: { type: String, default: '' },
  registerUrl: { type: String, required: true },
  nextUrl: { type: String, default: '' },
  initial: { type: Object, default: () => ({}) },
  serverErrors: { type: Object, default: () => ({}) },
});

const form = reactive({
  username: props.initial.username || '',
  password: '',
});

const errors = ref(normalizeServerErrors(props.serverErrors));
const isSubmitting = ref(false);

function clearError(field) {
  delete errors.value[field];
  delete errors.value.__all__;
}

function validate() {
  const nextErrors = {};
  if (!form.username.trim()) {
    nextErrors.username = 'Please enter your username.';
  }
  if (!form.password) {
    nextErrors.password = 'Please enter your password.';
  }
  errors.value = nextErrors;
  return Object.keys(nextErrors).length === 0;
}

function handleSubmit(event) {
  if (!validate()) {
    event.preventDefault();
    return;
  }
  isSubmitting.value = true;
}
</script>

<template>
  <div class="rounded-2xl bg-white p-6 sm:p-8 shadow-sm ring-1 ring-slate-200/80">
    <div class="mb-6">
      <h1 class="text-2xl font-bold tracking-tight text-slate-900">Welcome back</h1>
      <p class="mt-1.5 text-sm text-slate-500">Sign in to manage your projects and tasks.</p>
    </div>

    <div
      v-if="errors.__all__"
      class="mb-5 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
      role="alert"
    >
      {{ errors.__all__ }}
    </div>

    <form :action="actionUrl" method="post" @submit="handleSubmit" novalidate class="space-y-4">
      <input type="hidden" name="csrfmiddlewaretoken" :value="csrfToken" />
      <input v-if="nextUrl" type="hidden" name="next" :value="nextUrl" />

      <div>
        <label for="id_username" class="block text-sm font-medium text-slate-700 mb-1.5">Username</label>
        <input
          id="id_username"
          name="username"
          type="text"
          autocomplete="username"
          required
          v-model="form.username"
          @input="clearError('username')"
          placeholder="Enter your username"
          :class="
            errors.username
              ? 'border-red-400 focus:border-red-500 focus:ring-red-200'
              : 'border-slate-300 focus:border-blue-500 focus:ring-blue-200'
          "
          class="w-full rounded-xl border bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder-slate-400 shadow-sm transition focus:outline-none focus:ring-4"
        />
        <p v-if="errors.username" class="mt-1.5 text-xs font-medium text-red-600">
          {{ errors.username }}
        </p>
      </div>

      <PasswordInput
        id="id_password"
        name="password"
        label="Password"
        v-model="form.password"
        :error="errors.password"
        placeholder="Enter your password"
        autocomplete="current-password"
        @clear-error="clearError('password')"
      />

      <button
        type="submit"
        :disabled="isSubmitting"
        class="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-blue-700 focus:outline-none focus:ring-4 focus:ring-blue-200 disabled:opacity-60 disabled:cursor-not-allowed transition"
      >
        <span
          v-if="isSubmitting"
          class="inline-block h-4 w-4 animate-spin rounded-full border-2 border-white border-t-transparent"
        ></span>
        <span>{{ isSubmitting ? 'Signing in...' : 'Log in' }}</span>
      </button>
    </form>

    <div class="mt-6 pt-5 border-t border-slate-100 text-center text-sm text-slate-500">
      Don&apos;t have an account?
      <a :href="registerUrl" class="font-semibold text-blue-600 hover:text-blue-700">Create one</a>
    </div>
  </div>
</template>
