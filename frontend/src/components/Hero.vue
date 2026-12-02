<script setup>
import HeroArt from './HeroArt.vue'
defineProps({ eyebrow: String, title: String })
</script>
<template>
  <section class="hero">
    <div>
      <p class="eyebrow">{{ eyebrow }}</p>
      <h2>{{ title }}</h2>
      <p><slot /></p>
    </div>
    <HeroArt />
  </section>
</template>
