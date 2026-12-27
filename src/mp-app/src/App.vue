<script setup lang="ts">
onLaunch(() => {
  // 统一全站 uni.showModal 默认确认按钮主色为履证深海蓝 #2d69c1
  uni.addInterceptor('showModal', {
    invoke(args: UniApp.ShowModalOptions) {
      if (args && (!args.confirmColor || args.confirmColor.toLowerCase() === '#007aff')) {
        args.confirmColor = '#2d69c1'
      }
    },
  })
})
</script>

<style lang="scss">
@use './styles/base.scss';
</style>
