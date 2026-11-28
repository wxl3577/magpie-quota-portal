;(async function () {
  try {
    await magpie.ready
    if (!magpie.service) throw new Error("请使用公开查询页，或在此设备安装独立查询服务。")
    var url = new URL(magpie.service, location.href)
    var origin = new URL(location.href).searchParams.get("_o")
    if (origin) url.searchParams.set("_o", origin)
    location.replace(url.href)
  } catch (error) { document.getElementById("status").textContent = error.message }
})()
