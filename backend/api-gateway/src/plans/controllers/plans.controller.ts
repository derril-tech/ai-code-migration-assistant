import {
    Controller,
    Get,
    Post,
    Body,
    Param,
    UseGuards,
    Request,
} from '@nestjs/common';
import {
    ApiTags,
    ApiOperation,
    ApiResponse,
    ApiBearerAuth
} from '@nestjs/swagger';
import { PlansService } from '../services/plans.service';
import { CreatePlanDto } from '../dto/create-plan.dto';
import { Plan } from '../../entities/plan.entity';

@ApiTags('plans')
@ApiBearerAuth()
@Controller('plans')
export class PlansController {
    constructor(private readonly plansService: PlansService) { }

    @Post()
    @ApiOperation({ summary: 'Create a migration plan for a project' })
    @ApiResponse({
        status: 201,
        description: 'Plan created successfully',
        type: Plan
    })
    async create(
        @Body() createPlanDto: CreatePlanDto,
        @Request() req: any
    ): Promise<Plan> {
        return this.plansService.create(createPlanDto, req.user.id);
    }

    @Get('project/:projectId')
    @ApiOperation({ summary: 'Get all plans for a project' })
    @ApiResponse({
        status: 200,
        description: 'List of plans',
        type: [Plan]
    })
    async findAll(
        @Param('projectId') projectId: string,
        @Request() req: any
    ): Promise<Plan[]> {
        return this.plansService.findAll(projectId, req.user.id);
    }

    @Get(':id')
    @ApiOperation({ summary: 'Get a specific plan' })
    @ApiResponse({
        status: 200,
        description: 'Plan details',
        type: Plan
    })
    async findOne(
        @Param('id') id: string,
        @Request() req: any
    ): Promise<Plan> {
        return this.plansService.findOne(id, req.user.id);
    }
}
