# Draft issue for swat-model/swatplus: rain and evaporation on a channel's footprint are counted twice

Draft for Andrew to read, edit and post himself. Not posted. Once it is, its number goes in
README.md, docs/design.md and patches/62.0.1/fixes/0006-channel-surface-opt-in.patch, and the patch is
dropped from the first SWAT+ release that fixes it.

---

**Title:** A channel takes rain and evaporation on its bankfull footprint, which the HRUs already cover, so the
footprint's water is counted twice

**Version:** 62.0.1: `sd_channel_sediment3.f90`, `ch_rtmusk.f90`. The same on main as of 6f51536 (Oct 16, 2026).

## What the code does

`sd_channel_sediment3.f90` adds the day's rain on the channel's bankfull width times its length to the inflow,
whenever the channel has any:

```fortran
      !! add precip to inflow - km * m * 1000 m/km * ha/10000 m2 = ha
      ch_wat_d(ich)%area_ha = sd_ch(ich)%chl * sd_ch(ich)%chw / 10.
      !! m3 = 10. * mm * ha
      precip = 10. * wst(iwst)%weat%precip * ch_wat_d(ich)%area_ha
      ch_wat_d(ich)%precip = precip
      rto = precip / ht1%flo
      ob(icmd)%tsin(:) = (1. + rto) * ob(icmd)%tsin(:)
      ht1%flo = ht1%flo + precip
```

and `ch_rtmusk.f90` takes evaporation from the same area out of the channel's storage:

```fortran
          topw = 1000. * sd_ch(jrch)%chl * sd_ch(jrch)%chw
        ...
        evap = bsn_prm%evrch * wst(iwst)%weat%pet * topw / 1000.
```

The HRUs cover the whole watershed, the channels' footprint included: in a QSWAT+ project they add up to the
watershed's area. So the rain on the footprint falls twice, once on the land and once on the channel, and its
evaporation is taken twice. The model's water balance takes in more rain than falls on the watershed.

## Why it matters

Most of the time it is small: the footprint is about 1% of a watershed. But the two copies behave differently.
After a dry spell the land holds nearly all of a storm, while the channel passes all the rain that falls on it, so
the second copy can be most of the storm's streamflow. Since the rain goes into the inflow (`ht1`) after the
inflow is printed (`ch_in_d`, `channel_sd_day.txt`'s `flo_in`), a balance of a channel's printed inflow, outflow,
seepage, evaporation and storage shows water made on the day a dry channel first fills, unless the `precip` column
is added. That is how we found it.

Rappahannock River above Fredericksburg, VA (USGS 01668000, 4,134 km2; 1,183 channels; HRUs adding up to 413,152
ha; daily step, Muskingum routing). The channels' bankfull footprint is 4,088 ha, 1.0% of the watershed. On
2002-08-28, the first rain of note after a summer drought, 44 mm on average:

- rain on the channels: 1.92 million m3 (22.2 m3/s over the day); simulated flow at Fredericksburg that day:
  19.0 m3/s;
- over the storm (Aug 28 - Sep 1) 2.2 million m3 of rain on channels, about the whole excess of the simulated
  storm volume over what the land, groundwater and point sources sent;
- the main stem (89 ha of channel in the outlet reach alone, 51,490 m3 that day) takes most of it.

On the bundled `refdata/Osu_1hru` (one HRU of 10 ha draining one channel 27 m wide and 3.4 km long, 9.3 ha) the
channel's rain in 2010-2012 is 409,792 m3, more than the 389,940 m3 the HRU sends it.

## Proposed fix

Count the footprint once. The simplest way keeps the HRUs as they are and leaves the rain and evaporation on the
footprint to them:

```fortran
!! sd_channel_sediment3.f90: no rain on the channel (the HRUs cover its footprint)
      precip = 0.

!! ch_rtmusk.f90: no evaporation from the channel (likewise)
        evap = 0.
```

With that, on Osu_1hru with `rte_cha` 1 and 0, each day's channel and floodplain balance (`object.prt`
`cha_fp`) closes with no rain or evaporation term, and the HRUs and aquifer are unchanged. A dry channel filling
in a storm stores no more than its inflow less its outflow and seepage.

The other way, rain straight to the channel and evaporation from open water, means taking the footprint out of
the HRUs (each routing unit's land less its channels' bankfull area), which is a choice for the developers and the
editor: the `chl * chw` footprint is also the bankfull width whatever the flow, so in a dry spell the channel
"evaporates" across a bed that's mostly dry.

## Related

Reservoirs do the same in `res_control.f90` (`res_wat_d%precip = 10. * precip * area_ha`, added to `res%flo`),
where a reservoir's surface is usually also in the HRUs; not checked here.
