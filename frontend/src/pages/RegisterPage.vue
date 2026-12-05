<script setup>
import { computed, reactive, ref } from 'vue';
import PasswordInput from '../components/PasswordInput.vue';
import { getPasswordStrength, normalizeServerErrors } from '../utils/authHelpers';

const props = defineProps({
  csrfToken: { type: String, required: true },
  actionUrl: { type: String, default: '' },
  loginUrl: { type: String, required: true },
  initial: { type: Object, default: () => ({}) },
  serverErrors: { type: Object, default: () => ({}) },
  roleChoices: { type: Array, default: () => [] },
});

const defaultRoles = [
  { value: 'sales_executive', label: 'Sales Executive' },
  { value: 'finance', label: 'Finance' },
  { value: 'quality_assurance', label: 'Quality Assurance' },
  { value: 'plant_engineer', label: 'Plant Engineer' },
  { value: 'sales_manager', label: 'Sales Manager' },
  { value: 'client_coordinator', label: 'Client Coordinator' },
  { value: 'administrator', label: 'Administrator' },
  { value: 'guests', label: 'Guests' },
];

const availableRoles = computed(() =>
  props.roleChoices.length > 0 ? props.roleChoices : defaultRoles
);

const form = reactive({
  username: props.initial.username || '',
  email: props.initial.email || '',
  first_name: props.initial.first_name || '',
  last_name: props.initial.last_name || '',
  role: props.initial.role || '',
  password1: '',
  password2: '',
});

const errors = ref(normalizeServerErrors(props.serverErrors));
const isSubmitting = ref(false);

const strength = computed(() => getPasswordStrength(form.password1));
const passwordsMatch = computed(
  () => Boolean(form.password2) && form.password1 === form.password2
);

function clearError(field) {
  delete errors.value[field];
  delete errors.value.__all__;
}

function validate() {
  const nextErrors = {};
  if (!form.username.trim()) {
    nextErrors.username = 'Username is required.';
  }
  const email = form.email.trim();
  if (!email) {
    nextErrors.email = 'Email address is required.';
  } else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
    nextErrors.email = 'Please enter a valid email address.';
  }
  if (!form.role) {
    nextErrors.role = 'Please select a role.';
  }
  if (!form.password1) {
    nextErrors.password1 = 'Password is required.';
  } else if (form.password1.length < 8) {
    nextErrors.password1 = 'Password must be at least 8 characters.';
  }
  if (!form.password2) {
    nextErrors.password2 = 'Please confirm your password.';
  } else if (form.password1 !== form.password2) {
    nextErrors.password2 = 'Passwords do not match.';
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
      <h1 class="text-2xl font-bold tracking-tight text-slate-900">Create your account</h1>
      <p class="mt-1.5 text-sm text-slate-500">Set up your workspace in seconds.</p>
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
          placeholder="Choose a username"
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

      <div>
        <label for="id_email" class="block text-sm font-medium text-slate-700 mb-1.5">Email address</label>
        <input
          id="id_email"
          name="email"
          type="email"
          autocomplete="email"
          required
          v-model="form.email"
          @input="clearError('email')"
          placeholder="you@example.com"
          :class="
            errors.email
              ? 'border-red-400 focus:border-red-500 focus:ring-red-200'
              : 'border-slate-300 focus:border-blue-500 focus:ring-blue-200'
          "
          class="w-full rounded-xl border bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder-slate-400 shadow-sm transition focus:outline-none focus:ring-4"
        />
        <p v-if="errors.email" class="mt-1.5 text-xs font-medium text-red-600">
          {{ errors.email }}
        </p>
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div>
          <label for="id_first_name" class="block text-sm font-medium text-slate-700 mb-1.5">
            First name <span class="text-slate-400 font-normal">(optional)</span>
          </label>
          <input
            id="id_first_name"
            name="first_name"
            type="text"
            autocomplete="given-name"
            v-model="form.first_name"
            placeholder="First name"
            class="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder-slate-400 shadow-sm transition focus:border-blue-500 focus:outline-none focus:ring-4 focus:ring-blue-200"
          />
        </div>
        <div>
          <label for="id_last_name" class="block text-sm font-medium text-slate-700 mb-1.5">
            Last name <span class="text-slate-400 font-normal">(optional)</span>
          </label>
          <input
            id="id_last_name"
            name="last_name"
            type="text"
            autocomplete="family-name"
            v-model="form.last_name"
            placeholder="Last name"
            class="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder-slate-400 shadow-sm transition focus:border-blue-500 focus:outline-none focus:ring-4 focus:ring-blue-200"
          />
        </div>
      </div>

      <div>
        <label for="id_role" class="block text-sm font-medium text-slate-700 mb-1.5">Role</label>
        <select
          id="id_role"
          name="role"
          required
          v-model="form.role"
          @change="clearError('role')"
          :class="
            errors.role
              ? 'border-red-400 focus:border-red-500 focus:ring-red-200'
              : 'border-slate-300 focus:border-blue-500 focus:ring-blue-200'
          "
          class="w-full rounded-xl border bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-sm transition focus:outline-none focus:ring-4"
        >
          <option value="" disabled>Select your role</option>
          <option v-for="option in availableRoles" :key="option.value" :value="option.value">
            {{ option.label }}
          </option>
        </select>
        <p v-if="errors.role" class="mt-1.5 text-xs font-medium text-red-600">
          {{ errors.role }}
        </p>
      </div>

      <PasswordInput
        id="id_password1"
        name="password1"
        label="Password"
        v-model="form.password1"
        :error="errors.password1"
        placeholder="At least 8 characters"
        autocomplete="new-password"
        @clear-error="clearError('password1')"
      >
        <div v-if="form.password1" class="mt-2 space-y-1">
          <div class="h-1.5 w-full rounded-full bg-slate-100 overflow-hidden">
            <div class="h-full transition-all duration-300 rounded-full" :class="strength.barClass"></div>
          </div>
          <p class="text-xs text-slate-500">
            Strength: <span class="font-semibold text-slate-700">{{ strength.label }}</span>
          </p>
        </div>
      </PasswordInput>

      <PasswordInput
        id="id_password2"
        name="password2"
        label="Confirm password"
        v-model="form.password2"
        :error="errors.password2"
        placeholder="Repeat your password"
        autocomplete="new-password"
        @clear-error="clearError('password2')"
      >
        <p v-if="passwordsMatch" class="mt-1.5 text-xs font-medium text-emerald-600">
          Passwords match
        </p>
      </PasswordInput>

      <button
        type="submit"
        :disabled="isSubmitting"
        class="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-blue-700 focus:outline-none focus:ring-4 focus:ring-blue-200 disabled:opacity-60 disabled:cursor-not-allowed transition"
      >
        <span
          v-if="isSubmitting"
          class="inline-block h-4 w-4 animate-spin rounded-full border-2 border-white border-t-transparent"
        ></span>
        <span>{{ isSubmitting ? 'Creating account...' : 'Create account' }}</span>
      </button>
    </form>

    <div class="mt-6 pt-5 border-t border-slate-100 text-center text-sm text-slate-500">
      Already have an account?
      <a :href="loginUrl" class="font-semibold text-blue-600 hover:text-blue-700">Log in</a>
    </div>
  </div>
</template>
