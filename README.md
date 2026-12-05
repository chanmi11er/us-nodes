# 美国节点库 🇺🇸

只含**美国节点**的 Clash 订阅，每 **4 小时**自动更新一次（北京时间 00:00 / 04:00 / 08:00 / 12:00 / 16:00 / 20:00）。

## 订阅地址

在 Clash Verge 里新建订阅，粘贴下面任一地址：

```
https://raw.githubusercontent.com/chanmi11er/us-nodes/main/us.yaml
```

备用（jsDelivr 镜像，不用代理也能打开）：

```
https://cdn.jsdelivr.net/gh/chanmi11er/us-nodes@main/us.yaml
```

导入后在配置里选 `🇺🇸 美国节点`（手动挑）或 `♻️ 美国自动选择`（自动测速挑最快的）。

规则很简单：国内网站直连，其他走美国节点。

## 只有节点列表的版本

`us-proxies.yaml` 只有节点，没有分组和规则，适合当代理集合并进自己的配置：

```
https://raw.githubusercontent.com/chanmi11er/us-nodes/main/us-proxies.yaml
```

## 节点从哪来

从 22 个公开免费订阅聚合（crazygeeky、TelegaVPN、Barabama、AutoMergePublicNodes、clashfree、NodesRadar、freestash 当日文件等），先按节点名字筛出美国节点，再按服务器真实 IP 查归属地，只留真在美国的，去重后取 300 个。每个源最多取 60 个，避免大池子独占名额；只留加密协议（ss/vless/vmess/trojan/hysteria 等），明文 http/socks5 和 Clash Meta 不支持的 ssr 会过滤掉。聚合脚本在 `scripts/aggregate.py`，更新流程在 `.github/workflows/update.yml`。

## 注意

- 免费共享节点，质量不稳定：导进去后批量测一下延迟，挑有延迟的用；用着用着死了就等下一次更新。
- 验证是在海外做的，国内连不连得通、速度如何，自己测了才算数。
- 只适合看视频、刷 X / YouTube / Instagram，**别用来登银行、邮箱等敏感账号**。
- 导入时新建订阅，别盖掉现有的分流配置。
