# Standard names

The curated variables are named by the rules of [CSDMS Standard
Names](https://csdms.colorado.edu/wiki/CSDMS_Standard_Names): an object, then `__`, then a quantity.
The registry ([csdms/standard_names_registry](https://github.com/csdms/standard_names_registry)) was
last updated on 2016-08-03, so most names here are new, built by its rules. Status `registry` means
the name is in that registry's `names.txt` (pinned in `tests/data/csdms_names.txt`); `new` means it
isn't. For a new name, the closest registry name is given where one is close. It is a pointer for a
coupler, not always the same quantity.

The table lists every curated variable in the catalog's order. In/out is `in and out` for a variable
that can be set (it can always be read back) and `out` for one that can only be read. Units are what
`get_var_units` gives. A project's catalog leaves out a variable whose grid has no objects, and the
species families have a row per species: `sulfate`, `calcium`, `magnesium`, `sodium`, `potassium`,
`chloride`, `carbonate` and `bicarbonate` (SWAT+'s `so4`, `ca`, `mg`, `na`, `k`, `cl`, `co3`, `hco3`)
only with the salt module on, then `nitrate-as-nitrogen` (`no3`) and `phosphorus~soluble` (`solp`)
always. The model variable is the SWAT+ 62.0.1 value it reads or sets; docs/design.md (Variables)
has the details. The last column gives the name each variable had up to 0.24.0: 0.25.0 renamed
112 of the 146 to the conventions below, so that one quantity has one name across Northline's
BMI wrappers.

Conventions, as applied:

- A name in the registry with the same meaning and dimension is used as it is
  (`channel_exit_water_x-section__volume_flow_rate`, `soil_water_sat-zone_top__recharge_volume_flux`).
- `volume_flow_rate` (m3 s-1), `volume_flux` (m s-1) and `mass_flow_rate` (kg s-1) are kept whole, with
  the process before them (`percolation_volume_flux`, `groundwater_exchange_mass_flow_rate`); direction
  goes on the object (`reservoir_water~incoming`, `aquifer_water~outgoing`).
- A multi-word object is hyphenated (`point-source`, `place-of-use`, `sat-zone`), and daily extremes are
  `diurnal_max_of_` and `diurnal_min_of_`.
- Substances are spelled out, with the basis after `-as-` (`nitrate-as-nitrogen`) and kinds after `~`
  (`phosphorus~soluble`, `nitrogen~organic`); sediment classes follow the registry's `sediment_sand`.

`tests/test_standard_names.py` holds this table to the catalog: every curated name passes the CSN
grammar, the table lists exactly the catalog's curated names with their direction and units, and
each status matches the pinned registry.

The generated reads, one per column of SWAT+'s daily output records (`hru_wb:perc`,
`channel_sd:flo_out`), are not standard names and are not in the table. They keep SWAT+'s own names,
`<file>:<column>`, for anyone who knows its output files (README, Every printed daily column).

| BMI name | in/out | units | status | closest registry name | model variable | meaning | name before 0.25.0 |
|---|---|---|---|---|---|---|---|
| `channel_exit_water_x-section__volume_flow_rate` | out | m3 s-1 | registry |  | `ch_out_d(i)%flo` | the day's outflow from the channel (`flo_out`) | `channel_water__volume_outflow_rate` |
| `channel_water__volume` | out | m3 | registry |  | `ch_stor(i)%flo` | water stored in the channel at the end of the day (`flo_stor`) | same |
| `channel_entrance_water_x-section__volume_flow_rate` | out | m3 s-1 | registry |  | `ch_in_d(i)%flo` | the day's net inflow to the channel (`flo_in`) | `channel_water__volume_inflow_rate` |
| `aquifer_water__volume` | out | m3 | new |  | `aqu_d(i)%stor` (mm) x area | water stored in the aquifer (`stor`) | same |
| `soil_water_sat-zone_top__depth` | out | m | registry |  | `aqu_d(i)%dep_wt` | depth to the aquifer's water table (`dep_wt`) | `soil_water_table_surface__depth` |
| `aquifer_water~outgoing__volume_flow_rate` | out | m3 s-1 | new |  | `ob(iob)%hd(1)%flo` | the aquifer's return flow (`flo`) | `aquifer_water__volume_outflow_rate` |
| `soil_water_sat-zone_top__recharge_volume_flux` | out | m s-1 | registry |  | `aqu_d(i)%rchrg` (mm/day) | recharge reaching the aquifer (`rchrg`) | `soil_water_table__recharge_rate` |
| `point-source_water__volume_flow_rate` | in and out | m3 s-1 | new | `land_surface_water_source__volume_flow_rate` | `recall(i)%hd(day,yr)%flo` | a point source's flow; negative is a withdrawal | `point_source_water__volume_flow_rate` |
| `place-of-use_water__demand_volume_flow_rate` | in and out | m3 s-1 | new |  | `pou(i)%demand` | a water allocation place of use's demand | `place_of_use_water__volume_demand_rate` |
| `place-of-use_water__withdrawal_volume_flow_rate` | out | m3 s-1 | new |  | `poud_met(i)%duty_tot%deliv` | what the place of use actually took | `place_of_use_water__volume_withdrawal_rate` |
| `channel_water__depth` | out | m | new | `channel_water__mean_depth` | rating curve (`rcurv_interp_flo`) at `ch_out_d(i)%flo` | the channel's water depth at the day's mean outflow | same |
| `channel_water__groundwater_exchange_volume_flow_rate` | in and out | m3 s-1 | new |  | gains into `ob(iob)%trans`; losses from `ht2` | water exchanged with groundwater, positive into the channel | `channel_water__groundwater_volume_exchange_rate` |
| `soil_layer__temperature` | in and out | degC | new | `soil__temperature` | `soil(j)%phys(k)%tmp` | a soil layer's temperature | same |
| `snowpack__liquid-equivalent_depth` | out | m | registry |  | `hru(j)%sno_mm` | the HRU's snow water equivalent (`sno_final`) | same |
| `soil_water__percolation_volume_flux` | out | m s-1 | new |  | `hwb_d(j)%perc` (mm/day) | water leaving the bottom of the soil profile (`perc`) | `soil_water__percolation_rate` |
| `land_surface_water__evapotranspiration_volume_flux` | out | m s-1 | new | `land_surface_water__evaporation_volume_flux` | `hwb_d(j)%et` (mm/day) | actual evapotranspiration (`et`) | `land_surface__evapotranspiration_rate` |
| `land_surface_water__potential_evapotranspiration_volume_flux` | out | m s-1 | new | `land_surface_water__potential_evaporation_volume_flux` | `hwb_d(j)%pet` (mm/day) | potential evapotranspiration (`pet`) | `land_surface__potential_evapotranspiration_rate` |
| `soil_water__depth` | out | m | new |  | `soil(j)%sw` (mm) | the profile's water above the wilting point (`sw_final`) | same |
| `atmosphere_water__precipitation_leq-volume_flux` | in and out | m s-1 | registry |  | `pcp(i)%ts` (mm/day) | a precipitation gage's daily record | same |
| `atmosphere_bottom_air__diurnal_max_of_temperature` | in and out | degC | new | `atmosphere_bottom_air__temperature` | `tmp(i)%ts` | a temperature gage's daily maximum | `atmosphere_bottom_air__max_of_temperature` |
| `atmosphere_bottom_air__diurnal_min_of_temperature` | in and out | degC | new | `atmosphere_bottom_air__temperature` | `tmp(i)%ts2` | a temperature gage's daily minimum | `atmosphere_bottom_air__min_of_temperature` |
| `land_surface_radiation~incoming~shortwave__energy_flux` | in and out | W m-2 | registry |  | `slr(i)%ts` (MJ/m2/day) | a solar radiation gage's daily record | same |
| `atmosphere_bottom_air_water~vapor__relative_saturation` | in and out | 1 | registry |  | `hmd(i)%ts` | a humidity gage's daily relative humidity | same |
| `atmosphere_bottom_air_flow__reference_height_speed` | in and out | m s-1 | registry |  | `wnd(i)%ts` | a wind gage's daily wind speed | `atmosphere_bottom_air_flow__speed` |
| `soil_layer_water__groundwater_inflow_volume_flux` | in and out | m s-1 | new |  | added to `soil(j)%phys(k)%st` and `gwsoilq(j)` | groundwater into a soil layer | `soil_layer_water__groundwater_inflow_rate` |
| `soil_water__groundwater_inflow_volume_flux` | out | m s-1 | new |  | `hwb_d(j)%gwsoil` (mm/day) | groundwater into the HRU's soil (`gwsoilq`) | `soil_water__groundwater_inflow_rate` |
| `soil_layer_bottom__depth` | out | m | new |  | `soil(j)%phys(k)%d` (mm) | depth to the bottom of a soil layer | same |
| `soil_layer__thickness` | out | m | new | `soil__thickness` | `soil(j)%phys(k)%thick` (mm) | a soil layer's thickness | same |
| `soil_layer_water__depth` | out | m | new |  | `soil(j)%phys(k)%st` (mm) | a layer's water above the wilting point | same |
| `soil_layer_water__wilting-point_depth` | out | m | new | `soil_water__wilting-point_volume_fraction` | `soil(j)%phys(k)%wpmm` (mm) | a layer's water at the wilting point | `soil_layer_water__wilting_point_depth` |
| `soil_layer_water__field-capacity_depth` | out | m | new | `soil_water__field-capacity_volume_fraction` | `soil(j)%phys(k)%fc` (mm) | a layer's water at field capacity, above the wilting point | `soil_layer_water__field_capacity_depth` |
| `soil_layer_water__saturated_depth` | out | m | new | `soil_water__saturated_volume_fraction` | `soil(j)%phys(k)%ul` (mm) | a layer's water at saturation, above the wilting point | `soil_layer_water__saturation_depth` |
| `soil_layer__saturated_hydraulic_conductivity` | out | m s-1 | new | `soil__saturated_hydraulic_conductivity` | `soil(j)%phys(k)%k` (mm/hr) | a layer's saturated hydraulic conductivity | same |
| `soil_layer_water_nitrate-as-nitrogen__groundwater_inflow_mass_flow_rate` | in and out | kg s-1 | new |  | added to `soil1(j)%mn(k)%no3` and `gwsoiln` | nitrate (as N) with a layer's groundwater inflow | `soil_layer_water_no3__groundwater_inflow_mass_rate` |
| `soil_layer_water_phosphorus~soluble__groundwater_inflow_mass_flow_rate` | in and out | kg s-1 | new |  | added to `soil1(j)%mp(k)%lab` and `gwsoilp` | soluble P with a layer's groundwater inflow | `soil_layer_water_solp__groundwater_inflow_mass_rate` |
| `soil_water_nitrate-as-nitrogen__groundwater_inflow_mass_flow_rate` | out | kg s-1 | new |  | `hnb_d(j)%gwsoiln` (kg/ha) x area | nitrate (as N) with the HRU's groundwater inflow | `soil_water_no3__groundwater_inflow_mass_rate` |
| `soil_water_phosphorus~soluble__groundwater_inflow_mass_flow_rate` | out | kg s-1 | new |  | `hnb_d(j)%gwsoilp` (kg/ha) x area | soluble P with the HRU's groundwater inflow | `soil_water_solp__groundwater_inflow_mass_rate` |
| `land_irrigation_water__volume_flow_rate` | out | m3 s-1 | new |  | `irrig(j)%applied + irrig(j)%runoff` (mm) x area | the day's irrigation on the HRU from any source | same |
| `reservoir_water__volume` | out | m3 | new |  | `res(i)%flo` | water stored in the reservoir (`stor`) | same |
| `reservoir_water_surface__area` | out | m2 | new | `lake_surface__area` | `res_wat_d(i)%area_ha` | the reservoir's surface area | same |
| `reservoir_water~incoming__volume_flow_rate` | out | m3 s-1 | new | `lake_water~incoming__volume_flow_rate` | `ht1%flo` in `res_control` | the reservoir's inflow (`flo_in`) | `reservoir_water__volume_inflow_rate` |
| `reservoir_water~outgoing__volume_flow_rate` | out | m3 s-1 | new | `lake_water~outgoing__volume_flow_rate` | `ht2%flo` in `res_control` | the reservoir's release (`flo_out`) | `reservoir_water__volume_outflow_rate` |
| `reservoir_water__precipitation_volume_flow_rate` | out | m3 s-1 | new |  | `res_wat_d(i)%precip` | precipitation on the reservoir | same |
| `reservoir_water__evaporation_volume_flow_rate` | out | m3 s-1 | new |  | `res_wat_d(i)%evap` | evaporation from the reservoir | same |
| `reservoir_water__seepage_volume_flow_rate` | out | m3 s-1 | new |  | `res_wat_d(i)%seep` before a set loss | SWAT+'s own seepage from the reservoir | same |
| `reservoir_water__groundwater_exchange_volume_flow_rate` | in and out | m3 s-1 | new |  | gains into `res(i)%flo` and `ht1`; losses from `res(i)%flo` | water exchanged with groundwater, positive into the reservoir | `reservoir_water__groundwater_volume_exchange_rate` |
| `channel_water__irrigation_withdrawal_volume_flow_rate` | out | m3 s-1 | new |  | `irrig(j)%water%flo` by source channel (`exch_irr_take`) | what irrigation took from the channel | same |
| `reservoir_water__irrigation_withdrawal_volume_flow_rate` | out | m3 s-1 | new |  | `irrig(j)%water%flo` by source reservoir (`exch_irr_take`) | what irrigation took from the reservoir | same |
| `land_irrigation_water__withdrawal_volume_flow_rate` | out | m3 s-1 | new |  | `irrig(j)%water%flo` by HRU (`exch_irr_take`) | what the HRU's irrigation took from channels and reservoirs | same |
| `land_irrigation_water__infiltration_volume_flow_rate` | in and out | m3 s-1 | new |  | added to `irrig(j)%applied` (mm) | irrigation from outside SWAT+ that enters the soil | same |
| `land_irrigation_water__runoff_volume_flow_rate` | in and out | m3 s-1 | new |  | added to `irrig(j)%runoff` (mm) | irrigation from outside SWAT+ that runs off | same |
| `land_irrigation_water_nitrate-as-nitrogen__mass_flow_rate` | in and out | kg s-1 | new |  | added to `soil1(j)%mn(1)%no3` (kg/ha) | nitrate (as N) with irrigation from outside SWAT+ | `land_irrigation_water_no3__mass_flow_rate` |
| `land_irrigation_water_phosphorus~soluble__mass_flow_rate` | in and out | kg s-1 | new |  | added to `soil1(j)%mp(1)%lab` (kg/ha) | soluble P with irrigation from outside SWAT+ | `land_irrigation_water_solp__mass_flow_rate` |
| `soil_surface_cover__mass-per-area_density` | in and out | kg m-2 | new |  | `cover` in `et_act` (kg/ha) | the soil cover of the day's soil evaporation | same |
| `land_vegetation__above-ground_mass-per-area_density` | out | kg m-2 | new |  | `pl_mass(j)%ab_gr_com%m` (kg/ha) | the plant community's above-ground mass | same |
| `land_vegetation_leaf__mass-per-area_density` | out | kg m-2 | new |  | `pl_mass(j)%leaf_com%m` (kg/ha) | the plant community's leaf mass | same |
| `land_surface_residue__mass-per-area_density` | out | kg m-2 | new |  | `pl_mass(j)%rsd_tot%m` (kg/ha) | surface residue (`residue`) | same |
| `soil_layer__sat-zone_flag` | in and out | 1 | new |  | `hly_held` (the wrapper's) | 1 for a layer held below a water table, 0 if not | `soil_layer__saturated_zone_flag` |
| `land_surface_water__saturation-excess_runoff_volume_flux` | out | m s-1 | new |  | what `swr_satexcess` sends out of the top of the profile (mm/day) | the day's saturation excess | `land_surface_water__saturation_excess_runoff_rate` |
| `soil_water__rejected_groundwater_inflow_volume_flux` | out | m s-1 | new |  | `nt_day` (the wrapper's, mm/day) | groundwater set for the day that held layers couldn't take | `soil_water__groundwater_inflow_not_taken_rate` |
| `land_surface_water__runoff_volume_flux` | out | m s-1 | registry |  | `hwb_d(j)%surq_gen` (mm/day) | surface runoff leaving the HRU (`surq_gen`) | `land_surface_water__runoff_rate` |
| `soil_water__lateral_flow_volume_flux` | out | m s-1 | new |  | `hwb_d(j)%latq` (mm/day) | lateral flow out of the soil profile (`latq`) | `soil_water__lateral_flow_rate` |
| `snowpack__melt_volume_flux` | out | m s-1 | registry |  | `hwb_d(j)%snomlt` (mm/day) | the day's snowmelt, water equivalent (`snomlt`) | `snowpack__melt_rate` |
| `channel_water__outflow_taken_fraction` | in and out | 1 | new |  | share of `ht2` after routing (`exch_channel`) | the share of the channel's outflow taken | same |
| `channel_water__outflow_taken_volume_flow_rate` | out | m3 s-1 | new |  | share of `ht2%flo` taken (`exch_channel`) | what the outflow share took | `channel_water__outflow_taken_volume_rate` |
| `channel_water__transmission_loss_volume_flow_rate` | out | m3 s-1 | new |  | `ch_fp_wb(i)%tl` / 86400 | the routing's own transmission loss | same |
| `channel_floodplain_water__volume` | out | m3 | new |  | `fp_stor(i)%flo` | water on the channel's floodplain | `channel_water__floodplain_volume` |
| `channel_water__diversion_volume_flow_rate` | out | m3 s-1 | new |  | `ht2%flo` before `wallo_control` less after | water allocation's take from the channel | same |
| `channel_water__withdrawal_volume_flow_rate` | in and out | m3 s-1 | new |  | volume of `ht2%flo` taken (`exch_channel`) | what a withdrawal takes, no more than leaves the pass-by flow | new in 0.28.0 |
| `channel_water__pass-by_volume_flow_rate` | in and out | m3 s-1 | new |  | the `ht2%flo` a withdrawal has to leave (`exch_channel`) | the flow a withdrawal leaves | new in 0.28.0 |
| `channel_water_sulfate__mass_concentration` | out | kg m-3 | new |  | `obcs(iob)%hd(1)%salt(k)` over `ob(iob)%hd(1)%flo` | the day's outflow concentration of sulfate | `channel_water_so4__mass_concentration` |
| `channel_water_calcium__mass_concentration` | out | kg m-3 | new |  | `obcs(iob)%hd(1)%salt(k)` over `ob(iob)%hd(1)%flo` | the day's outflow concentration of calcium | `channel_water_ca__mass_concentration` |
| `channel_water_magnesium__mass_concentration` | out | kg m-3 | new |  | `obcs(iob)%hd(1)%salt(k)` over `ob(iob)%hd(1)%flo` | the day's outflow concentration of magnesium | `channel_water_mg__mass_concentration` |
| `channel_water_sodium__mass_concentration` | out | kg m-3 | new |  | `obcs(iob)%hd(1)%salt(k)` over `ob(iob)%hd(1)%flo` | the day's outflow concentration of sodium | `channel_water_na__mass_concentration` |
| `channel_water_potassium__mass_concentration` | out | kg m-3 | new |  | `obcs(iob)%hd(1)%salt(k)` over `ob(iob)%hd(1)%flo` | the day's outflow concentration of potassium | `channel_water_k__mass_concentration` |
| `channel_water_chloride__mass_concentration` | out | kg m-3 | new |  | `obcs(iob)%hd(1)%salt(k)` over `ob(iob)%hd(1)%flo` | the day's outflow concentration of chloride | `channel_water_cl__mass_concentration` |
| `channel_water_carbonate__mass_concentration` | out | kg m-3 | new |  | `obcs(iob)%hd(1)%salt(k)` over `ob(iob)%hd(1)%flo` | the day's outflow concentration of carbonate | `channel_water_co3__mass_concentration` |
| `channel_water_bicarbonate__mass_concentration` | out | kg m-3 | new |  | `obcs(iob)%hd(1)%salt(k)` over `ob(iob)%hd(1)%flo` | the day's outflow concentration of bicarbonate | `channel_water_hco3__mass_concentration` |
| `channel_water_nitrate-as-nitrogen__mass_concentration` | out | kg m-3 | new |  | `ob(iob)%hd(1)%no3` over `%flo` | the day's outflow concentration of nitrate (as N) | `channel_water_no3__mass_concentration` |
| `channel_water_phosphorus~soluble__mass_concentration` | out | kg m-3 | new |  | `ob(iob)%hd(1)%solp` over `%flo` | the day's outflow concentration of soluble P | `channel_water_solp__mass_concentration` |
| `channel_water_sulfate__groundwater_exchange_mass_flow_rate` | in and out | kg s-1 | new |  | gains into `hcs1`; losses from `hcs2` | sulfate exchanged with groundwater, positive into the channel | `channel_water_so4__groundwater_mass_exchange_rate` |
| `channel_water_calcium__groundwater_exchange_mass_flow_rate` | in and out | kg s-1 | new |  | gains into `hcs1`; losses from `hcs2` | calcium exchanged with groundwater, positive into the channel | `channel_water_ca__groundwater_mass_exchange_rate` |
| `channel_water_magnesium__groundwater_exchange_mass_flow_rate` | in and out | kg s-1 | new |  | gains into `hcs1`; losses from `hcs2` | magnesium exchanged with groundwater, positive into the channel | `channel_water_mg__groundwater_mass_exchange_rate` |
| `channel_water_sodium__groundwater_exchange_mass_flow_rate` | in and out | kg s-1 | new |  | gains into `hcs1`; losses from `hcs2` | sodium exchanged with groundwater, positive into the channel | `channel_water_na__groundwater_mass_exchange_rate` |
| `channel_water_potassium__groundwater_exchange_mass_flow_rate` | in and out | kg s-1 | new |  | gains into `hcs1`; losses from `hcs2` | potassium exchanged with groundwater, positive into the channel | `channel_water_k__groundwater_mass_exchange_rate` |
| `channel_water_chloride__groundwater_exchange_mass_flow_rate` | in and out | kg s-1 | new |  | gains into `hcs1`; losses from `hcs2` | chloride exchanged with groundwater, positive into the channel | `channel_water_cl__groundwater_mass_exchange_rate` |
| `channel_water_carbonate__groundwater_exchange_mass_flow_rate` | in and out | kg s-1 | new |  | gains into `hcs1`; losses from `hcs2` | carbonate exchanged with groundwater, positive into the channel | `channel_water_co3__groundwater_mass_exchange_rate` |
| `channel_water_bicarbonate__groundwater_exchange_mass_flow_rate` | in and out | kg s-1 | new |  | gains into `hcs1`; losses from `hcs2` | bicarbonate exchanged with groundwater, positive into the channel | `channel_water_hco3__groundwater_mass_exchange_rate` |
| `channel_water_nitrate-as-nitrogen__groundwater_exchange_mass_flow_rate` | in and out | kg s-1 | new |  | gains into `ob(iob)%trans`; losses from `ht2` | nitrate (as N) exchanged with groundwater, positive into the channel | `channel_water_no3__groundwater_mass_exchange_rate` |
| `channel_water_phosphorus~soluble__groundwater_exchange_mass_flow_rate` | in and out | kg s-1 | new |  | gains into `ob(iob)%trans`; losses from `ht2` | soluble P exchanged with groundwater, positive into the channel | `channel_water_solp__groundwater_mass_exchange_rate` |
| `soil_water_sat-zone_top_sulfate__recharge_mass_flow_rate` | out | kg s-1 | new |  | `obcs(iob)%hin(1)%salt(k)` | sulfate reaching the aquifer with recharge | `aquifer_water_so4__recharge_mass_rate` |
| `soil_water_sat-zone_top_calcium__recharge_mass_flow_rate` | out | kg s-1 | new |  | `obcs(iob)%hin(1)%salt(k)` | calcium reaching the aquifer with recharge | `aquifer_water_ca__recharge_mass_rate` |
| `soil_water_sat-zone_top_magnesium__recharge_mass_flow_rate` | out | kg s-1 | new |  | `obcs(iob)%hin(1)%salt(k)` | magnesium reaching the aquifer with recharge | `aquifer_water_mg__recharge_mass_rate` |
| `soil_water_sat-zone_top_sodium__recharge_mass_flow_rate` | out | kg s-1 | new |  | `obcs(iob)%hin(1)%salt(k)` | sodium reaching the aquifer with recharge | `aquifer_water_na__recharge_mass_rate` |
| `soil_water_sat-zone_top_potassium__recharge_mass_flow_rate` | out | kg s-1 | new |  | `obcs(iob)%hin(1)%salt(k)` | potassium reaching the aquifer with recharge | `aquifer_water_k__recharge_mass_rate` |
| `soil_water_sat-zone_top_chloride__recharge_mass_flow_rate` | out | kg s-1 | new |  | `obcs(iob)%hin(1)%salt(k)` | chloride reaching the aquifer with recharge | `aquifer_water_cl__recharge_mass_rate` |
| `soil_water_sat-zone_top_carbonate__recharge_mass_flow_rate` | out | kg s-1 | new |  | `obcs(iob)%hin(1)%salt(k)` | carbonate reaching the aquifer with recharge | `aquifer_water_co3__recharge_mass_rate` |
| `soil_water_sat-zone_top_bicarbonate__recharge_mass_flow_rate` | out | kg s-1 | new |  | `obcs(iob)%hin(1)%salt(k)` | bicarbonate reaching the aquifer with recharge | `aquifer_water_hco3__recharge_mass_rate` |
| `soil_water_sat-zone_top_nitrate-as-nitrogen__recharge_mass_flow_rate` | out | kg s-1 | new |  | `ob(iob)%hin%no3` | nitrate (as N) reaching the aquifer with recharge | `aquifer_water_no3__recharge_mass_rate` |
| `soil_water_sat-zone_top_phosphorus~soluble__recharge_mass_flow_rate` | out | kg s-1 | new |  | `ob(iob)%hin%solp` | soluble P reaching the aquifer with recharge | `aquifer_water_solp__recharge_mass_rate` |
| `point-source_water_sulfate__mass_flow_rate` | in and out | kg s-1 | new |  | `rec_salt(i)%hd_salt(day,yr)%salt(k)` | a point source's load of sulfate | `point_source_water_so4__mass_flow_rate` |
| `point-source_water_calcium__mass_flow_rate` | in and out | kg s-1 | new |  | `rec_salt(i)%hd_salt(day,yr)%salt(k)` | a point source's load of calcium | `point_source_water_ca__mass_flow_rate` |
| `point-source_water_magnesium__mass_flow_rate` | in and out | kg s-1 | new |  | `rec_salt(i)%hd_salt(day,yr)%salt(k)` | a point source's load of magnesium | `point_source_water_mg__mass_flow_rate` |
| `point-source_water_sodium__mass_flow_rate` | in and out | kg s-1 | new |  | `rec_salt(i)%hd_salt(day,yr)%salt(k)` | a point source's load of sodium | `point_source_water_na__mass_flow_rate` |
| `point-source_water_potassium__mass_flow_rate` | in and out | kg s-1 | new |  | `rec_salt(i)%hd_salt(day,yr)%salt(k)` | a point source's load of potassium | `point_source_water_k__mass_flow_rate` |
| `point-source_water_chloride__mass_flow_rate` | in and out | kg s-1 | new |  | `rec_salt(i)%hd_salt(day,yr)%salt(k)` | a point source's load of chloride | `point_source_water_cl__mass_flow_rate` |
| `point-source_water_carbonate__mass_flow_rate` | in and out | kg s-1 | new |  | `rec_salt(i)%hd_salt(day,yr)%salt(k)` | a point source's load of carbonate | `point_source_water_co3__mass_flow_rate` |
| `point-source_water_bicarbonate__mass_flow_rate` | in and out | kg s-1 | new |  | `rec_salt(i)%hd_salt(day,yr)%salt(k)` | a point source's load of bicarbonate | `point_source_water_hco3__mass_flow_rate` |
| `point-source_water_nitrate-as-nitrogen__mass_flow_rate` | in and out | kg s-1 | new |  | `recall(i)%hd(day,yr)%no3` | a point source's load of nitrate (as N) | `point_source_water_no3__mass_flow_rate` |
| `point-source_water_phosphorus~soluble__mass_flow_rate` | in and out | kg s-1 | new |  | `recall(i)%hd(day,yr)%solp` | a point source's load of soluble P | `point_source_water_solp__mass_flow_rate` |
| `channel_water_sulfate__outflow_taken_mass_flow_rate` | out | kg s-1 | new |  | share of `hcs2%salt(k)` taken (`exch_channel_cs`) | sulfate the outflow share took | `channel_water_so4__outflow_taken_mass_rate` |
| `channel_water_calcium__outflow_taken_mass_flow_rate` | out | kg s-1 | new |  | share of `hcs2%salt(k)` taken (`exch_channel_cs`) | calcium the outflow share took | `channel_water_ca__outflow_taken_mass_rate` |
| `channel_water_magnesium__outflow_taken_mass_flow_rate` | out | kg s-1 | new |  | share of `hcs2%salt(k)` taken (`exch_channel_cs`) | magnesium the outflow share took | `channel_water_mg__outflow_taken_mass_rate` |
| `channel_water_sodium__outflow_taken_mass_flow_rate` | out | kg s-1 | new |  | share of `hcs2%salt(k)` taken (`exch_channel_cs`) | sodium the outflow share took | `channel_water_na__outflow_taken_mass_rate` |
| `channel_water_potassium__outflow_taken_mass_flow_rate` | out | kg s-1 | new |  | share of `hcs2%salt(k)` taken (`exch_channel_cs`) | potassium the outflow share took | `channel_water_k__outflow_taken_mass_rate` |
| `channel_water_chloride__outflow_taken_mass_flow_rate` | out | kg s-1 | new |  | share of `hcs2%salt(k)` taken (`exch_channel_cs`) | chloride the outflow share took | `channel_water_cl__outflow_taken_mass_rate` |
| `channel_water_carbonate__outflow_taken_mass_flow_rate` | out | kg s-1 | new |  | share of `hcs2%salt(k)` taken (`exch_channel_cs`) | carbonate the outflow share took | `channel_water_co3__outflow_taken_mass_rate` |
| `channel_water_bicarbonate__outflow_taken_mass_flow_rate` | out | kg s-1 | new |  | share of `hcs2%salt(k)` taken (`exch_channel_cs`) | bicarbonate the outflow share took | `channel_water_hco3__outflow_taken_mass_rate` |
| `channel_water_nitrate-as-nitrogen__outflow_taken_mass_flow_rate` | out | kg s-1 | new |  | share of `ht2%no3` taken (`exch_channel`) | nitrate (as N) the outflow share took | `channel_water_no3__outflow_taken_mass_rate` |
| `channel_water_phosphorus~soluble__outflow_taken_mass_flow_rate` | out | kg s-1 | new |  | share of `ht2%solp` taken (`exch_channel`) | soluble P the outflow share took | `channel_water_solp__outflow_taken_mass_rate` |
| `channel_water_sulfate__withdrawal_mass_flow_rate` | out | kg s-1 | new |  | share of `hcs2%salt(k)` taken (`exch_channel_cs`) | sulfate a withdrawal took | new in 0.28.0 |
| `channel_water_calcium__withdrawal_mass_flow_rate` | out | kg s-1 | new |  | share of `hcs2%salt(k)` taken (`exch_channel_cs`) | calcium a withdrawal took | new in 0.28.0 |
| `channel_water_magnesium__withdrawal_mass_flow_rate` | out | kg s-1 | new |  | share of `hcs2%salt(k)` taken (`exch_channel_cs`) | magnesium a withdrawal took | new in 0.28.0 |
| `channel_water_sodium__withdrawal_mass_flow_rate` | out | kg s-1 | new |  | share of `hcs2%salt(k)` taken (`exch_channel_cs`) | sodium a withdrawal took | new in 0.28.0 |
| `channel_water_potassium__withdrawal_mass_flow_rate` | out | kg s-1 | new |  | share of `hcs2%salt(k)` taken (`exch_channel_cs`) | potassium a withdrawal took | new in 0.28.0 |
| `channel_water_chloride__withdrawal_mass_flow_rate` | out | kg s-1 | new |  | share of `hcs2%salt(k)` taken (`exch_channel_cs`) | chloride a withdrawal took | new in 0.28.0 |
| `channel_water_carbonate__withdrawal_mass_flow_rate` | out | kg s-1 | new |  | share of `hcs2%salt(k)` taken (`exch_channel_cs`) | carbonate a withdrawal took | new in 0.28.0 |
| `channel_water_bicarbonate__withdrawal_mass_flow_rate` | out | kg s-1 | new |  | share of `hcs2%salt(k)` taken (`exch_channel_cs`) | bicarbonate a withdrawal took | new in 0.28.0 |
| `channel_water_nitrate-as-nitrogen__withdrawal_mass_flow_rate` | out | kg s-1 | new |  | share of `ht2%no3` taken (`exch_channel`) | nitrate (as N) a withdrawal took | new in 0.28.0 |
| `channel_water_phosphorus~soluble__withdrawal_mass_flow_rate` | out | kg s-1 | new |  | share of `ht2%solp` taken (`exch_channel`) | soluble P a withdrawal took | new in 0.28.0 |
| `point-source_water_sediment__mass_flow_rate` | in and out | kg s-1 | new |  | `recall(i)%hd(day,yr)%sed` (t/day) | a point source's load of sediment | `point_source_water_sed__mass_flow_rate` |
| `point-source_water_nitrogen~organic__mass_flow_rate` | in and out | kg s-1 | new |  | `recall(i)%hd(day,yr)%orgn` (kg/day) | a point source's load of organic N | `point_source_water_orgn__mass_flow_rate` |
| `point-source_water_phosphorus~organic__mass_flow_rate` | in and out | kg s-1 | new |  | `recall(i)%hd(day,yr)%sedp` (kg/day) | a point source's load of organic P | `point_source_water_sedp__mass_flow_rate` |
| `point-source_water_ammonium-as-nitrogen__mass_flow_rate` | in and out | kg s-1 | new |  | `recall(i)%hd(day,yr)%nh3` (kg/day) | a point source's load of ammonium N | `point_source_water_nh3__mass_flow_rate` |
| `point-source_water_nitrite-as-nitrogen__mass_flow_rate` | in and out | kg s-1 | new |  | `recall(i)%hd(day,yr)%no2` (kg/day) | a point source's load of nitrite N | `point_source_water_no2__mass_flow_rate` |
| `point-source_water_chlorophyll-a__mass_flow_rate` | in and out | kg s-1 | new |  | `recall(i)%hd(day,yr)%chla` (kg/day) | a point source's load of chlorophyll a | `point_source_water_chla__mass_flow_rate` |
| `point-source_water_carbonaceous-biochemical-oxygen-demand__mass_flow_rate` | in and out | kg s-1 | new |  | `recall(i)%hd(day,yr)%cbod` (kg/day) | a point source's load of carbonaceous BOD | `point_source_water_cbod__mass_flow_rate` |
| `point-source_water_oxygen~dissolved__mass_flow_rate` | in and out | kg s-1 | new |  | `recall(i)%hd(day,yr)%dox` (kg/day) | a point source's load of dissolved oxygen | `point_source_water_dox__mass_flow_rate` |
| `point-source_water_sediment_sand__mass_flow_rate` | in and out | kg s-1 | new |  | `recall(i)%hd(day,yr)%san` (t/day) | a point source's load of sand | `point_source_water_san__mass_flow_rate` |
| `point-source_water_sediment_silt__mass_flow_rate` | in and out | kg s-1 | new |  | `recall(i)%hd(day,yr)%sil` (t/day) | a point source's load of silt | `point_source_water_sil__mass_flow_rate` |
| `point-source_water_sediment_clay__mass_flow_rate` | in and out | kg s-1 | new |  | `recall(i)%hd(day,yr)%cla` (t/day) | a point source's load of clay | `point_source_water_cla__mass_flow_rate` |
| `point-source_water_sediment_aggregate~small__mass_flow_rate` | in and out | kg s-1 | new |  | `recall(i)%hd(day,yr)%sag` (t/day) | a point source's load of small aggregates | `point_source_water_sag__mass_flow_rate` |
| `point-source_water_sediment_aggregate~large__mass_flow_rate` | in and out | kg s-1 | new |  | `recall(i)%hd(day,yr)%lag` (t/day) | a point source's load of large aggregates | `point_source_water_lag__mass_flow_rate` |
| `point-source_water_sediment_gravel__mass_flow_rate` | in and out | kg s-1 | new |  | `recall(i)%hd(day,yr)%grv` (t/day) | a point source's load of gravel | `point_source_water_grv__mass_flow_rate` |
| `land_surface__area` | out | m2 | new |  | `hru(j)%area_ha` | the HRU's area now | same |
| `channel_entrance_water_x-section_sediment__mass_flow_rate` | out | kg s-1 | new | `channel_water_sediment~suspended__mass_flow_rate` | `ch_sed_bud(i)%in_sed` (t) | sediment into the channel (`in_sed`) | `channel_water_sed__inflow_mass_rate` |
| `channel_exit_water_x-section_sediment__mass_flow_rate` | out | kg s-1 | new | `channel_exit_water_x-section_sediment~suspended__mass_flow_rate` | `ob(iob)%hd(1)%sed` (t) | sediment out of the channel (`out_sed`) | `channel_water_sed__outflow_mass_rate` |
| `channel_water_sediment__floodplain_deposition_mass_flow_rate` | out | kg s-1 | new |  | `ch_sed_bud(i)%fp_dep` (t) | sediment deposited on the floodplain | `channel_water_sed__floodplain_deposition_mass_rate` |
| `channel_water_sediment__bed_deposition_mass_flow_rate` | out | kg s-1 | new |  | `ch_sed_bud(i)%ch_dep` (t) | sediment deposited on the bed | `channel_water_sed__bed_deposition_mass_rate` |
| `channel_water_sediment__bank_erosion_mass_flow_rate` | out | kg s-1 | new |  | `ch_sed_bud(i)%bank_ero` (t) | sediment eroded from the banks | `channel_water_sed__bank_erosion_mass_rate` |
| `channel_water_sediment__bed_erosion_mass_flow_rate` | out | kg s-1 | new |  | `ch_sed_bud(i)%bed_ero` (t) | sediment eroded from the bed | `channel_water_sed__bed_erosion_mass_rate` |
| `channel_water_sediment__seepage_mass_flow_rate` | out | kg s-1 | new |  | share of `ch_stor(i)%sed` the transmission loss takes (`exch_channel_seep`) | sediment lost with the channel's seepage | `channel_water_sed__seepage_mass_rate` |
| `channel_water_sediment__outflow_taken_mass_flow_rate` | out | kg s-1 | new |  | share of `ht2%sed` taken (`exch_channel`) | sediment the outflow share took | `channel_water_sed__outflow_taken_mass_rate` |
| `channel_water_sediment__withdrawal_mass_flow_rate` | out | kg s-1 | new |  | share of `ht2%sed` taken (`exch_channel`) | sediment a withdrawal took | new in 0.28.0 |
| `channel_water_sediment__groundwater_exchange_mass_flow_rate` | out | kg s-1 | new |  | a loss's share of `ht2%sed` (`exch_channel`) | sediment a groundwater loss took; negative, out of the channel | `channel_water_sed__groundwater_mass_exchange_rate` |
| `channel_water_sediment__mass` | out | kg | new |  | `ch_stor(i)%sed + fp_stor(i)%sed` (t) | sediment stored in the channel and its floodplain | `channel_water_sed__mass` |
| `land_surface_water__runoff_curve_number` | in and out | 1 | new |  | `cnday(j)` | the curve number the day's runoff took | same |
| `land_surface_water__runoff_curve_number_max_retention_depth` | out | m | new |  | `smx(j)` (mm) | the retention at the curve number for dry conditions | same |
| `land_surface_water__effective_precipitation_volume_flux` | out | m s-1 | new |  | `precip_eff` (mm/day) | rain and snowmelt less the canopy's catch, with run-on, that the curve number splits | `land_surface_water__effective_precipitation_rate` |
| `land_surface__land-use_index` | in and out | 1 | new |  | `hru(j)%land_use_mgt` | the HRU's land use, its row in landuse.lum; a set runs SWAT+'s `lu_change` | none (new) |
| `land_vegetation__mass-per-area_density` | out | kg m-2 | new |  | Σ `pl_mass(j)%tot(ipl)%m` (kg/ha) | the plants' whole mass, above ground and roots, summed over the plants at the read | none (new) |
| `land_vegetation_nitrogen__mass-per-area_density` | out | kg m-2 | new |  | Σ `pl_mass(j)%tot(ipl)%n` (kg/ha) | the plants' nitrogen, summed over the plants at the read | none (new) |
| `land_vegetation_phosphorus__mass-per-area_density` | out | kg m-2 | new |  | Σ `pl_mass(j)%tot(ipl)%p` (kg/ha) | the plants' phosphorus, summed over the plants at the read | none (new) |
| `land_surface_residue_nitrogen__mass-per-area_density` | out | kg m-2 | new |  | `pl_mass(j)%rsd_tot%n` (kg/ha) | the surface residue's nitrogen, summed over the plants at the read | none (new) |
| `land_surface_residue_phosphorus__mass-per-area_density` | out | kg m-2 | new |  | `pl_mass(j)%rsd_tot%p` (kg/ha) | the surface residue's phosphorus, summed over the plants at the read | none (new) |
| `soil_residue__mass-per-area_density` | out | kg m-2 | new |  | Σ `soil1(j)%pl(ipl)%rsd(k)%m` (kg/ha) | fresh residue in the soil layers, summed over the plants at the read | none (new) |
| `soil_residue_nitrogen__mass-per-area_density` | out | kg m-2 | new |  | Σ `soil1(j)%pl(ipl)%rsd(k)%n` (kg/ha) | its nitrogen, summed over the plants at the read | none (new) |
| `soil_residue_phosphorus__mass-per-area_density` | out | kg m-2 | new |  | Σ `soil1(j)%pl(ipl)%rsd(k)%p` (kg/ha) | its phosphorus, summed over the plants at the read | none (new) |
